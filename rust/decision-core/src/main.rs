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
    let input = serde_json::from_reader(BufReader::new(io::stdin().lock()))?;
    let report = tft_decision_core::evaluate(input)?;
    serde_json::to_writer(io::stdout().lock(), &report)?;
    println!();
    Ok(())
}
