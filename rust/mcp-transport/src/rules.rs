//! Offline tft_rules. Configuration enters at startup, outside the MCP arguments.

mod profile;

use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::sync::LazyLock;

use serde::Serialize;
use serde_json::{json, ser, Value};

use crate::read_only::{CAVEAT_ODDS, CHAMPS_PER_COST, MAX_INTEREST, POOL_COPIES, SHOP_ODDS};
use profile::{Profile, ProfileInfo};

const DEFAULT_MAX_COST: usize = POOL_COPIES.len();
const LEVEL_BY_STAGE: [u8; 8] = [0, 2, 4, 6, 8, 8, 9, 9];
const GUIDE_LEVEL_BY_STAGE: [u8; 8] = [0, 2, 4, 6, 7, 8, 9, 9];
const SET17: &str = include_str!("../../../src/data/set17.json");
const SET17_NOTE: &str =
    "Dữ liệu Set 17 (set cũ). Không phải set đang chơi; dùng để tham khảo cấu trúc.";

struct Tables {
    max_cost: usize,
    shop_odds: Vec<Value>,
    pool_copies: Vec<Value>,
    champs_per_cost: Vec<Value>,
}

impl Default for Tables {
    fn default() -> Self {
        Self {
            max_cost: DEFAULT_MAX_COST,
            shop_odds: std::iter::once(Value::Null)
                .chain(SHOP_ODDS.iter().map(|row| json!(row)))
                .collect(),
            pool_copies: std::iter::once(json!(0))
                .chain(POOL_COPIES.iter().map(|value| json!(value)))
                .collect(),
            champs_per_cost: std::iter::once(json!(0))
                .chain(CHAMPS_PER_COST.iter().map(|value| json!(value)))
                .collect(),
        }
    }
}

static DEFAULT_TABLES: LazyLock<Tables> = LazyLock::new(Tables::default);

#[derive(Default)]
pub struct RulesConfig {
    flags: Option<RuleFlags>,
    profile: Option<Profile>,
    set17_path: Option<PathBuf>,
}

impl RulesConfig {
    /// Resolve offline configuration before starting MCP. A roster override is read on each call.
    pub fn load(
        flags: Option<&str>,
        profile_path: Option<&Path>,
        patch: Option<&str>,
        set17_path: Option<PathBuf>,
    ) -> Result<Self, String> {
        let flags = RuleFlags::parse(flags.unwrap_or_default())?;
        let profile = match profile_path {
            Some(path) => {
                let data = fs::read_to_string(path).map_err(|error| file_error(path, &error))?;
                let data = serde_json::from_str(&data)
                    .map_err(|error| format!("{}: JSON không hợp lệ: {error}", path.display()))?;
                Some(Profile::resolve(&data, patch)?)
            }
            None if patch.is_some() => return Err("--patch cần --profile".into()),
            None => None,
        };
        Ok(Self {
            flags,
            profile,
            set17_path,
        })
    }

    pub(crate) fn response(&self) -> String {
        let tables = self
            .profile
            .as_ref()
            .map_or(&*DEFAULT_TABLES, |profile| &profile.tables);
        let info = self.profile.as_ref().map(|profile| &profile.info);
        let caveat = info.map_or_else(|| CAVEAT_ODDS.to_owned(), |p| {
            format!(
                "bảng tỉ lệ shop của set {}, bản yêu cầu {}, bản áp dụng {}, từ file hồ sơ, chưa xác minh",
                p.set,
                p.requested.as_deref().unwrap_or("mới nhất"),
                p.applied.as_deref().unwrap_or("không có")
            )
        });
        let level_by_stage = if self.flags.as_ref().is_some_and(|flags| flags.guide_levels) {
            &GUIDE_LEVEL_BY_STAGE
        } else {
            &LEVEL_BY_STAGE
        };

        let set17 = self.read_set17();
        let summary = match &set17 {
            Ok(data) => Set17::Summary {
                set: data.get("set"),
                name: data.get("name"),
                champion_count: data.get("championCount"),
                trait_count: data.get("traitCount"),
                champions_by_cost: data.get("championsByCost"),
                note: SET17_NOTE,
            },
            Err(error) => Set17::Error { error },
        };
        let response = RulesResponse {
            shop_odds: &tables.shop_odds,
            pool_copies: &tables.pool_copies,
            champs_per_cost: &tables.champs_per_cost,
            level_by_stage,
            max_cost: tables.max_cost,
            buy_xp_cost: 4,
            reroll_cost: 2,
            max_interest: MAX_INTEREST,
            profile: info,
            rules: self.flags.as_ref(),
            verified: false,
            caveat,
            set17: summary,
        };

        let mut bytes = Vec::new();
        let mut serializer =
            ser::Serializer::with_formatter(&mut bytes, NodePretty(ser::PrettyFormatter::new()));
        response
            .serialize(&mut serializer)
            .expect("serializable rules response");
        String::from_utf8(bytes).expect("JSON is UTF-8")
    }

    fn read_set17(&self) -> Result<Value, String> {
        match &self.set17_path {
            Some(path) => {
                let text = fs::read_to_string(path).map_err(|error| file_error(path, &error))?;
                parse_set17(&text, path)
            }
            None => parse_set17(SET17, Path::new("src/data/set17.json")),
        }
    }
}

fn parse_set17(text: &str, path: &Path) -> Result<Value, String> {
    let data: Value = serde_json::from_str(text).map_err(|error| {
        format!(
            "không đọc được {}: JSON không hợp lệ: {error}",
            path.display()
        )
    })?;
    if data.is_null() {
        return Err(format!(
            "không đọc được {}: Cannot read properties of null (reading 'set')",
            path.display()
        ));
    }
    Ok(data)
}

fn file_error(path: &Path, error: &io::Error) -> String {
    let code = if error.kind() == io::ErrorKind::NotFound {
        "ENOENT: "
    } else {
        ""
    };
    format!("không đọc được {}: {code}{error}", path.display())
}

#[derive(Default, Serialize)]
#[serde(rename_all = "camelCase")]
struct RuleFlags {
    keep_interest: bool,
    early_level: bool,
    guide_levels: bool,
}

impl RuleFlags {
    fn parse(value: &str) -> Result<Option<Self>, String> {
        let names = value
            .split(',')
            .map(str::trim)
            .filter(|name| !name.is_empty());
        let mut names = names.peekable();
        if names.peek().is_none() {
            return Ok(None);
        }
        let mut flags = Self::default();
        for name in names {
            match name {
                "keepInterest" => flags.keep_interest = true,
                "earlyLevel" => flags.early_level = true,
                "guideLevels" => flags.guide_levels = true,
                _ => return Err(format!("TFT_RULES có tên không rõ: {name} (chọn trong keepInterest, earlyLevel, guideLevels)")),
            }
        }
        Ok(Some(flags))
    }
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct RulesResponse<'a> {
    shop_odds: &'a [Value],
    pool_copies: &'a [Value],
    champs_per_cost: &'a [Value],
    level_by_stage: &'a [u8],
    max_cost: usize,
    buy_xp_cost: u8,
    reroll_cost: u8,
    max_interest: i64,
    profile: Option<&'a ProfileInfo>,
    rules: Option<&'a RuleFlags>,
    verified: bool,
    caveat: String,
    set17: Set17<'a>,
}

#[derive(Serialize)]
#[serde(untagged)]
enum Set17<'a> {
    #[serde(rename_all = "camelCase")]
    Summary {
        #[serde(skip_serializing_if = "Option::is_none")]
        set: Option<&'a Value>,
        #[serde(skip_serializing_if = "Option::is_none")]
        name: Option<&'a Value>,
        #[serde(skip_serializing_if = "Option::is_none")]
        champion_count: Option<&'a Value>,
        #[serde(skip_serializing_if = "Option::is_none")]
        trait_count: Option<&'a Value>,
        #[serde(skip_serializing_if = "Option::is_none")]
        champions_by_cost: Option<&'a Value>,
        note: &'static str,
    },
    Error {
        error: &'a str,
    },
}

// The text is JSON.stringify(value, null, 2). Delegate layout to serde and
// render IEEE-754 numbers with the ECMAScript number-to-string algorithm.
struct NodePretty(ser::PrettyFormatter<'static>);

impl ser::Formatter for NodePretty {
    fn write_f64<W: Write + ?Sized>(&mut self, w: &mut W, value: f64) -> io::Result<()> {
        w.write_all(ryu_js::Buffer::new().format_finite(value).as_bytes())
    }
    fn write_i64<W: Write + ?Sized>(&mut self, w: &mut W, value: i64) -> io::Result<()> {
        self.write_f64(w, value as f64)
    }
    fn write_u64<W: Write + ?Sized>(&mut self, w: &mut W, value: u64) -> io::Result<()> {
        self.write_f64(w, value as f64)
    }
    fn begin_array<W: Write + ?Sized>(&mut self, w: &mut W) -> io::Result<()> {
        self.0.begin_array(w)
    }
    fn end_array<W: Write + ?Sized>(&mut self, w: &mut W) -> io::Result<()> {
        self.0.end_array(w)
    }
    fn begin_array_value<W: Write + ?Sized>(&mut self, w: &mut W, first: bool) -> io::Result<()> {
        self.0.begin_array_value(w, first)
    }
    fn end_array_value<W: Write + ?Sized>(&mut self, w: &mut W) -> io::Result<()> {
        self.0.end_array_value(w)
    }
    fn begin_object<W: Write + ?Sized>(&mut self, w: &mut W) -> io::Result<()> {
        self.0.begin_object(w)
    }
    fn end_object<W: Write + ?Sized>(&mut self, w: &mut W) -> io::Result<()> {
        self.0.end_object(w)
    }
    fn begin_object_key<W: Write + ?Sized>(&mut self, w: &mut W, first: bool) -> io::Result<()> {
        self.0.begin_object_key(w, first)
    }
    fn end_object_key<W: Write + ?Sized>(&mut self, w: &mut W) -> io::Result<()> {
        self.0.end_object_key(w)
    }
    fn begin_object_value<W: Write + ?Sized>(&mut self, w: &mut W) -> io::Result<()> {
        self.0.begin_object_value(w)
    }
    fn end_object_value<W: Write + ?Sized>(&mut self, w: &mut W) -> io::Result<()> {
        self.0.end_object_value(w)
    }
}
