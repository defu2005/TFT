use std::io::{self, BufReader};
use std::process::ExitCode;

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("tft-decision-core: {error}");
            ExitCode::FAILURE
        }
    }
}

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let evaluate = match args.as_slice() {
        [] => tft_decision_core::evaluate,
        [flag] if flag == "--trace" => tft_decision_core::evaluate_with_trace,
        _ => return Err("usage: tft-decision-core [--trace]".into()),
    };
    let input = serde_json::from_reader(BufReader::new(io::stdin().lock()))?;
    let report = evaluate(input)?;
    serde_json::to_writer(io::stdout().lock(), &report)?;
    println!();
    Ok(())
}
