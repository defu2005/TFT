use std::io::{self, BufReader, Write};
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
    let input = serde_json::from_reader(BufReader::new(io::stdin().lock()))?;
    let mut output = io::stdout().lock();
    match args.as_slice() {
        [] => serde_json::to_writer(&mut output, &tft_decision_core::evaluate(input)?)?,
        [flag] if flag == "--trace" => {
            serde_json::to_writer(&mut output, &tft_decision_core::evaluate_with_trace(input)?)?
        }
        [flag] if flag == "--explain-data" => serde_json::to_writer(
            &mut output,
            &tft_decision_core::evaluate_with_explanation(input)?,
        )?,
        _ => return Err("usage: tft-decision-core [--trace | --explain-data]".into()),
    }
    writeln!(output)?;
    Ok(())
}
