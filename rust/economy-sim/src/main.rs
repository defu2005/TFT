//! CLI batch theo seed. Không gọi runner Node.
//! Mặc định trùng pilot: seed 20261201, id `[0, 1000)`, 16 trial, 1 luồng, reserve 30.

use std::env;
use std::fs;
use std::io::{self, Write};
use std::process::ExitCode;
use std::time::Instant;

use economy_sim::{
    default_profile, rows_canonical_json, rows_sha256, run_range, Profile, RunResult,
    REFERENCE_COMMIT, SCHEMA,
};
use serde::Serialize;
use serde_json::Value;

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct ProfileHeader<'a> {
    label: &'a str,
    reserve: i32,
    scenario_reserve: i32,
    refresh_cost: i32,
    xp_per_buy: i32,
    xp_cost: i32,
    shop_size: i32,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct BatchDocument<'a> {
    schema: &'a str,
    reference_commit: &'a str,
    seed: u32,
    from: i32,
    to: i32,
    trials: i32,
    threads: u32,
    profile: ProfileHeader<'a>,
    rows_sha256: &'a str,
    rows: &'a [RunResult],
}

struct BatchArgs {
    seed: u32,
    from: i32,
    to: i32,
    trials: i32,
    threads: u32,
    profile: Profile,
    output: Option<String>,
}

fn main() -> ExitCode {
    match real_main() {
        Ok(()) => ExitCode::SUCCESS,
        Err(message) => {
            eprintln!("{message}");
            ExitCode::from(1)
        }
    }
}

fn real_main() -> Result<(), String> {
    let mut args = env::args().skip(1);
    let command = args.next().ok_or_else(usage)?;
    match command.as_str() {
        "batch" => batch(args.collect()),
        "check" => check(args.collect()),
        "-h" | "--help" | "help" => {
            println!("{}", usage());
            Ok(())
        }
        other => Err(format!("unknown command: {other}\n{}", usage())),
    }
}

fn usage() -> String {
    "usage: economy-sim batch [--seed N] [--from N] [--to N] [--scenarios N] [--trials N] [--reserve N] [--scenario-reserve N] [--threads 1] [--output PATH]\n       economy-sim check --input PATH".to_string()
}

fn batch(args: Vec<String>) -> Result<(), String> {
    let parsed = parse_batch(&args, true)?;
    let started = Instant::now();
    let rows = run_range(
        parsed.seed,
        parsed.from,
        parsed.to,
        parsed.trials,
        &parsed.profile,
    )
    .map_err(|error| error.0)?;
    let kernel_sec = started.elapsed().as_secs_f64();
    let digest = rows_sha256(&rows).map_err(|error| error.0)?;
    let document = BatchDocument {
        schema: SCHEMA,
        reference_commit: REFERENCE_COMMIT,
        seed: parsed.seed,
        from: parsed.from,
        to: parsed.to,
        trials: parsed.trials,
        threads: parsed.threads,
        profile: header(&parsed.profile),
        rows_sha256: &digest,
        rows: &rows,
    };
    let mut text = serde_json::to_string(&document).map_err(|error| error.to_string())?;
    text.push('\n');
    write_output(parsed.output.as_deref(), &text)?;
    let arm_sims = i64::from(parsed.to - parsed.from) * i64::from(parsed.trials) * 3;
    let rss = max_rss_kb();
    eprintln!(
        "tft.economy-kernel.summary schema={SCHEMA} seed={} from={} to={} trials={} threads={} arm_sims={arm_sims} rows_sha256={digest} kernel_sec={kernel_sec:.9} max_rss_kb={}",
        parsed.seed,
        parsed.from,
        parsed.to,
        parsed.trials,
        parsed.threads,
        rss.map(|value| value.to_string()).unwrap_or_else(|| "na".to_string()),
    );
    Ok(())
}

fn check(args: Vec<String>) -> Result<(), String> {
    let mut input = None;
    let mut index = 0;
    while index < args.len() {
        let arg = &args[index];
        if arg == "--input" {
            input = Some(required_value(&args, &mut index, "--input")?);
        } else {
            return Err(format!("unexpected option for check: {arg}"));
        }
        index += 1;
    }
    let path = input.ok_or_else(|| "check requires --input PATH".to_string())?;
    let text =
        fs::read_to_string(&path).map_err(|error| format!("failed to read {path}: {error}"))?;
    let document: Value =
        serde_json::from_str(&text).map_err(|error| format!("invalid JSON: {error}"))?;
    expect_str(&document, "schema", SCHEMA)?;
    expect_str(&document, "referenceCommit", REFERENCE_COMMIT)?;
    let seed = expect_u32(&document, "seed")?;
    let from = expect_i32(&document, "from")?;
    let to = expect_i32(&document, "to")?;
    let trials = expect_i32(&document, "trials")?;
    let threads = expect_u32(&document, "threads")?;
    if threads != 1 {
        return Err(format!(
            "this kernel is single-threaded; file has threads={threads}"
        ));
    }
    let profile_value = document
        .get("profile")
        .ok_or_else(|| "missing profile".to_string())?;
    let mut profile = default_profile();
    profile.reserve = expect_i32(profile_value, "reserve")?;
    profile.scenario_reserve = expect_i32(profile_value, "scenarioReserve")?;
    if expect_i32(profile_value, "refreshCost")? != profile.refresh_cost
        || expect_i32(profile_value, "xpPerBuy")? != profile.xp_per_buy
        || expect_i32(profile_value, "xpCost")? != profile.xp_cost
        || expect_i32(profile_value, "shopSize")? != profile.shop_size
    {
        return Err("profile knobs other than reserve are outside this CLI contract".into());
    }
    let expected_hash = expect_str_any(&document, "rowsSha256")?;
    let rows = run_range(seed, from, to, trials, &profile).map_err(|error| error.0)?;
    let actual_json = rows_canonical_json(&rows).map_err(|error| error.0)?;
    let actual_hash = economy_sim::sha256_hex(actual_json.as_bytes());
    if actual_hash != expected_hash {
        return Err(format!(
            "rowsSha256 mismatch: file {expected_hash} rust {actual_hash}"
        ));
    }
    let parsed: Vec<RunResult> = serde_json::from_value(document["rows"].clone())
        .map_err(|error| format!("rows do not match the contract: {error}"))?;
    if parsed != rows {
        return Err("row values differ from this kernel".into());
    }
    println!("parity ok rows={} rows_sha256={actual_hash}", rows.len());
    Ok(())
}

fn header(profile: &Profile) -> ProfileHeader<'_> {
    ProfileHeader {
        label: &profile.label,
        reserve: profile.reserve,
        scenario_reserve: profile.scenario_reserve,
        refresh_cost: profile.refresh_cost,
        xp_per_buy: profile.xp_per_buy,
        xp_cost: profile.xp_cost,
        shop_size: profile.shop_size,
    }
}

fn parse_batch(args: &[String], allow_output: bool) -> Result<BatchArgs, String> {
    let mut seed: u32 = 20261201;
    let mut from: i32 = 0;
    let mut to: Option<i32> = None;
    let mut scenarios: Option<i32> = None;
    let mut trials: i32 = 16;
    let mut threads: u32 = 1;
    let mut reserve: i32 = 30;
    let mut scenario_reserve: Option<i32> = None;
    let mut output = None;
    let mut index = 0;
    while index < args.len() {
        let arg = &args[index];
        let value = |index: &mut usize, name: &str| required_value(args, index, name);
        match arg.as_str() {
            "--seed" => seed = parse_seed(&value(&mut index, "--seed")?)?,
            "--from" => from = parse_count(&value(&mut index, "--from")?, "from", 0, 10_000_000)?,
            "--to" => {
                to = Some(parse_count(
                    &value(&mut index, "--to")?,
                    "to",
                    1,
                    10_000_000,
                )?)
            }
            "--scenarios" => {
                scenarios = Some(parse_count(
                    &value(&mut index, "--scenarios")?,
                    "scenarios",
                    1,
                    10_000_000,
                )?)
            }
            "--trials" => {
                trials = parse_count(&value(&mut index, "--trials")?, "trials", 1, 100_000)?
            }
            "--threads" => threads = parse_u32(&value(&mut index, "--threads")?, "threads", 1, 1)?,
            "--reserve" => {
                reserve = parse_count(&value(&mut index, "--reserve")?, "reserve", 0, 60)?
            }
            "--scenario-reserve" => {
                scenario_reserve = Some(parse_count(
                    &value(&mut index, "--scenario-reserve")?,
                    "scenario reserve",
                    0,
                    60,
                )?)
            }
            "--output" if allow_output => output = Some(value(&mut index, "--output")?),
            other => return Err(format!("unexpected option: {other}")),
        }
        index += 1;
    }
    let scenario_reserve = scenario_reserve.unwrap_or(reserve);
    if scenario_reserve < reserve || scenario_reserve > 60 {
        return Err(format!(
            "invalid scenario reserve: expected an integer in [{reserve}, 60]"
        ));
    }
    let to = match (to, scenarios) {
        (Some(_), Some(_)) => {
            return Err("pass only one of --to and --scenarios".into());
        }
        (Some(end), None) => end,
        (None, Some(count)) => from
            .checked_add(count)
            .ok_or_else(|| "scenario range overflows".to_string())?,
        (None, None) => from
            .checked_add(1000)
            .ok_or_else(|| "scenario range overflows".to_string())?,
    };
    if to <= from || to > 10_000_000 {
        return Err(format!(
            "invalid id range: expected 0 <= from < to <= 10000000, got {from}..{to}"
        ));
    }
    let mut profile = default_profile();
    profile.reserve = reserve;
    profile.scenario_reserve = scenario_reserve;
    Ok(BatchArgs {
        seed,
        from,
        to,
        trials,
        threads,
        profile,
        output,
    })
}

fn required_value(args: &[String], index: &mut usize, name: &str) -> Result<String, String> {
    *index += 1;
    args.get(*index)
        .cloned()
        .ok_or_else(|| format!("missing value for {name}"))
}

fn parse_seed(text: &str) -> Result<u32, String> {
    let value = parse_u64_token(text, "seed")?;
    u32::try_from(value).map_err(|_| "invalid seed: expected an integer in [0, 4294967295]".into())
}

fn parse_u32(text: &str, name: &str, min: u32, max: u32) -> Result<u32, String> {
    let value = parse_u64_token(text, name)?;
    let value = u32::try_from(value).map_err(|_| format!("invalid {name}"))?;
    if value < min || value > max {
        return Err(format!(
            "invalid {name}: expected an integer in [{min}, {max}]"
        ));
    }
    Ok(value)
}

fn parse_count(text: &str, name: &str, min: i32, max: i32) -> Result<i32, String> {
    let value = parse_u64_token(text, name)?;
    let value = i32::try_from(value).map_err(|_| format!("invalid {name}"))?;
    if value < min || value > max {
        return Err(format!(
            "invalid {name}: expected an integer in [{min}, {max}]"
        ));
    }
    Ok(value)
}

fn parse_u64_token(text: &str, name: &str) -> Result<u64, String> {
    if text.is_empty() || !text.bytes().all(|byte| byte.is_ascii_digit()) {
        return Err(format!("invalid {name}: expected an integer"));
    }
    text.parse::<u64>()
        .map_err(|_| format!("invalid {name}: expected an integer"))
}

fn write_output(path: Option<&str>, text: &str) -> Result<(), String> {
    match path {
        Some(path) => {
            let mut file = fs::File::create(path)
                .map_err(|error| format!("failed to write {path}: {error}"))?;
            file.write_all(text.as_bytes())
                .map_err(|error| format!("failed to write {path}: {error}"))?;
        }
        None => {
            let mut stdout = io::stdout().lock();
            stdout
                .write_all(text.as_bytes())
                .map_err(|error| format!("failed to write stdout: {error}"))?;
        }
    }
    Ok(())
}

fn max_rss_kb() -> Option<u64> {
    let text = fs::read_to_string("/proc/self/status").ok()?;
    for line in text.lines() {
        let Some(rest) = line.strip_prefix("VmHWM:") else {
            continue;
        };
        let kb = rest.split_whitespace().next()?;
        if kb.bytes().all(|byte| byte.is_ascii_digit()) {
            return kb.parse().ok();
        }
    }
    None
}

fn expect_str(value: &Value, key: &str, expected: &str) -> Result<(), String> {
    let actual = expect_str_any(value, key)?;
    if actual != expected {
        return Err(format!("{key} mismatch: {actual}"));
    }
    Ok(())
}

fn expect_str_any(value: &Value, key: &str) -> Result<String, String> {
    value
        .get(key)
        .and_then(Value::as_str)
        .map(str::to_string)
        .ok_or_else(|| format!("missing string field {key}"))
}

fn expect_i32(value: &Value, key: &str) -> Result<i32, String> {
    let number = value
        .get(key)
        .and_then(Value::as_i64)
        .ok_or_else(|| format!("missing integer field {key}"))?;
    i32::try_from(number).map_err(|_| format!("{key} is outside i32"))
}

fn expect_u32(value: &Value, key: &str) -> Result<u32, String> {
    let number = value
        .get(key)
        .and_then(Value::as_u64)
        .ok_or_else(|| format!("missing integer field {key}"))?;
    u32::try_from(number).map_err(|_| format!("{key} is outside u32"))
}
