//! Experimental synthetic shard runner for issue #41.

use std::collections::BTreeMap;
use std::env;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::process::{self, ExitCode};

use economy_sim::{profile_with_reserve, run_scenario, sha256_hex, ArmTotals, PoolPressure};
use serde::{Deserialize, Serialize};

const MANIFEST_SCHEMA: &str = "tft.economy-rust-shard-manifest.v1";
const SUMMARY_SCHEMA: &str = "tft.economy-rust-shard-summary.v1";
const PROFILE_LABEL: &str = "synthetic-default-profile";
const USAGE: &str = "usage: economy-shard MANIFEST.json FROM_SHARD TO_SHARD OUTPUT.json\n       economy-shard --describe-run MANIFEST.json";

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Manifest {
    schema: String,
    scenarios: u32,
    trials: u32,
    shard_size: u32,
    seed: u32,
    profile: ProfileSettings,
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct ProfileSettings {
    label: String,
    reserve: i32,
    scenario_reserve: i32,
}

impl Manifest {
    fn validate(&self) -> Result<(), Box<dyn std::error::Error>> {
        if self.schema != MANIFEST_SCHEMA {
            return Err(format!("expected manifest schema {MANIFEST_SCHEMA}").into());
        }
        if self.profile.label != PROFILE_LABEL {
            return Err(format!("expected profile {PROFILE_LABEL}").into());
        }
        if !(1..=10_000_000).contains(&self.scenarios)
            || !(1..=100_000).contains(&self.trials)
            || !(1..=10_000).contains(&self.shard_size)
        {
            return Err("scenarios, trials or shardSize outside the pilot bounds".into());
        }
        let reserve = self.profile.reserve;
        if !(0..=60).contains(&reserve) || !(reserve..=60).contains(&self.profile.scenario_reserve)
        {
            return Err("expected 0 <= reserve <= scenarioReserve <= 60".into());
        }
        Ok(())
    }
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Run<'a> {
    manifest: &'a Manifest,
    runner: &'static str,
    source_sha256: BTreeMap<&'static str, String>,
}

fn run_provenance(manifest: &Manifest) -> Run<'_> {
    let sources = [
        ("Cargo.lock", include_bytes!("../../Cargo.lock").as_slice()),
        ("Cargo.toml", include_bytes!("../../Cargo.toml").as_slice()),
        (
            "src/bin/economy-shard.rs",
            include_bytes!("economy-shard.rs").as_slice(),
        ),
        ("src/lib.rs", include_bytes!("../lib.rs").as_slice()),
        ("src/profile.rs", include_bytes!("../profile.rs").as_slice()),
        ("src/rng.rs", include_bytes!("../rng.rs").as_slice()),
        ("src/sim.rs", include_bytes!("../sim.rs").as_slice()),
    ];
    Run {
        manifest,
        runner: "rust/economy-sim/economy-shard",
        source_sha256: sources
            .into_iter()
            .map(|(path, bytes)| (path, sha256_hex(bytes)))
            .collect(),
    }
}

#[derive(Default, Serialize)]
#[serde(rename_all = "camelCase")]
struct Group {
    scenarios: u32,
    arms: ArmGroups,
    paired_hit: PairGroups,
}

#[derive(Default, Serialize)]
struct ArmGroups {
    hold: ArmTotals,
    roll: ArmTotals,
    level_then_roll: ArmTotals,
}

#[derive(Default, Serialize)]
struct PairGroups {
    roll_vs_hold: PairTotals,
    level_vs_roll: PairTotals,
}

#[derive(Default, Serialize)]
struct PairTotals {
    gain: i64,
    loss: i64,
}

fn add_arm(total: &mut ArmTotals, row: &ArmTotals) {
    total.hit += row.hit;
    total.copies += row.copies;
    total.gold += row.gold;
    total.interest += row.interest;
    total.level += row.level;
    total.refreshes += row.refreshes;
}

#[derive(Serialize)]
struct Summary<'a> {
    schema: &'static str,
    fingerprint: String,
    from: u32,
    to: u32,
    run: Run<'a>,
    groups: BTreeMap<String, Group>,
}

fn summarize(
    manifest: &Manifest,
    from: u32,
    to: u32,
) -> Result<Summary<'_>, Box<dyn std::error::Error>> {
    let shards = manifest.scenarios.div_ceil(manifest.shard_size);
    if from >= to || to > shards {
        return Err(format!("invalid shard range: expected 0 <= from < to <= {shards}").into());
    }

    let profile = profile_with_reserve(manifest.profile.reserve, manifest.profile.scenario_reserve);
    let start = from * manifest.shard_size;
    let end = (to * manifest.shard_size).min(manifest.scenarios);
    let mut groups: BTreeMap<String, Group> = BTreeMap::new();
    for id in start..end {
        let row = run_scenario(manifest.seed, id as i32, manifest.trials as i32, &profile)
            .map_err(|error| error.0)?;
        let pressure = match row.scenario.pool_pressure {
            PoolPressure::Open => "open",
            PoolPressure::Contested => "contested",
            PoolPressure::Depleted => "depleted",
        };
        for key in [
            "all".into(),
            format!("pool:{pressure}"),
            format!("tier:{}", row.scenario.target_tier),
            format!("level:{}", row.scenario.level),
            format!("need:{}", row.scenario.need),
        ] {
            let group = groups.entry(key).or_default();
            group.scenarios += 1;
            add_arm(&mut group.arms.hold, &row.arms.hold);
            add_arm(&mut group.arms.roll, &row.arms.roll);
            add_arm(&mut group.arms.level_then_roll, &row.arms.level_then_roll);
            group.paired_hit.roll_vs_hold.gain += row.paired_hit.roll_vs_hold.gain;
            group.paired_hit.roll_vs_hold.loss += row.paired_hit.roll_vs_hold.loss;
            group.paired_hit.level_vs_roll.gain += row.paired_hit.level_vs_roll.gain;
            group.paired_hit.level_vs_roll.loss += row.paired_hit.level_vs_roll.loss;
        }
    }

    let run = run_provenance(manifest);
    let fingerprint = sha256_hex(&serde_json::to_vec(&run)?);
    Ok(Summary {
        schema: SUMMARY_SCHEMA,
        fingerprint,
        from,
        to,
        run,
        groups,
    })
}

struct TemporaryFile(PathBuf);

impl TemporaryFile {
    fn create(output: &Path) -> io::Result<(Self, File)> {
        let output_name = output.file_name().ok_or_else(|| {
            io::Error::new(io::ErrorKind::InvalidInput, "output must name a file")
        })?;
        for attempt in 0..100 {
            let name = format!(".economy-shard-{}-{attempt}.tmp", process::id());
            if output_name == name.as_str() {
                continue;
            }
            let path = output.with_file_name(name);
            match OpenOptions::new().write(true).create_new(true).open(&path) {
                Ok(file) => return Ok((Self(path), file)),
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(error) => return Err(error),
            }
        }
        Err(io::Error::new(
            io::ErrorKind::AlreadyExists,
            "cannot allocate a temporary summary",
        ))
    }
}

impl Drop for TemporaryFile {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

fn publish(output: &Path, data: &[u8]) -> io::Result<()> {
    let (temporary, mut file) = TemporaryFile::create(output)?;
    let written = file.write_all(data).and_then(|_| file.sync_all());
    drop(file);
    written?;
    // The target becomes visible only when complete. An existing target wins.
    fs::hard_link(&temporary.0, output)
}

fn shard_index(value: &str) -> Result<u32, Box<dyn std::error::Error>> {
    if value.is_empty() || !value.bytes().all(|byte| byte.is_ascii_digit()) {
        return Err("shard index must be an unsigned decimal integer".into());
    }
    Ok(value.parse()?)
}

fn read_manifest(path: &Path) -> Result<Manifest, Box<dyn std::error::Error>> {
    let manifest: Manifest = serde_json::from_slice(&fs::read(path)?)?;
    manifest.validate()?;
    Ok(manifest)
}

fn execute() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    if args.len() == 1 && args[0] == "--help" {
        println!("{USAGE}");
        return Ok(());
    }
    if let [option, input] = args.as_slice() {
        if option == "--describe-run" {
            let manifest = read_manifest(Path::new(input))?;
            let mut output = io::stdout().lock();
            serde_json::to_writer(&mut output, &run_provenance(&manifest))?;
            output.write_all(b"\n")?;
            return Ok(());
        }
    }
    let [input, from, to, output] = args.as_slice() else {
        return Err(USAGE.into());
    };
    let from = shard_index(from.to_str().ok_or("invalid from shard index")?)?;
    let to = shard_index(to.to_str().ok_or("invalid to shard index")?)?;
    let manifest = read_manifest(Path::new(input))?;
    let summary = summarize(&manifest, from, to)?;
    let mut bytes = serde_json::to_vec(&summary)?;
    bytes.push(b'\n');
    publish(Path::new(output), &bytes)
        .map_err(|error| format!("cannot publish {}: {error}", Path::new(output).display()))?;
    Ok(())
}

fn main() -> ExitCode {
    match execute() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("economy-shard: {error}");
            ExitCode::FAILURE
        }
    }
}
