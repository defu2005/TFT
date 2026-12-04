//! Vòng đọc stdin / ghi stdout. Stdout chỉ nhận frame protocol.

use std::io::{Read, Write};

use crate::catalog::ToolCatalog;
use crate::framing::{Frame, FrameBuffer, FrameError, DEFAULT_MAX_BUFFER_SIZE};
use crate::message::{error_message, INTERNAL_ERROR};
use crate::session::{ServerInfo, Session};

pub fn serve_stdio<C, R, W>(
    catalog: C,
    info: ServerInfo,
    mut reader: R,
    mut writer: W,
) -> std::io::Result<()>
where
    C: ToolCatalog,
    R: Read,
    W: Write,
{
    let mut session = Session::new(catalog, info);
    let mut frames = FrameBuffer::with_limit(DEFAULT_MAX_BUFFER_SIZE);
    let mut chunk = [0u8; 8192];
    loop {
        let read = reader.read(&mut chunk)?;
        if read == 0 {
            frames.discard_partial();
            session.close();
            writer.flush()?;
            return Ok(());
        }
        match frames.push(&chunk[..read]) {
            Ok(batch) => {
                for frame in batch {
                    let messages = match frame {
                        Frame::Line(line) => session.handle_line(&line),
                        Frame::InvalidUtf8 => session.handle_invalid_utf8(),
                    };
                    for message in messages {
                        write_frame(&mut writer, &message)?;
                    }
                }
            }
            Err(FrameError::TooLarge { limit }) => {
                let message = error_message(
                    None,
                    INTERNAL_ERROR,
                    &format!("ReadBuffer exceeded maximum size of {limit} bytes"),
                );
                write_frame(&mut writer, &message)?;
                session.close();
                return Err(std::io::Error::other("ReadBuffer exceeded maximum size"));
            }
        }
    }
}

fn write_frame(writer: &mut impl Write, message: &serde_json::Value) -> std::io::Result<()> {
    let mut bytes = serde_json::to_vec(message).map_err(std::io::Error::other)?;
    bytes.push(b'\n');
    writer.write_all(&bytes)?;
    writer.flush()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::catalog::NodeAlignedCatalog;
    use serde_json::Value;

    #[test]
    fn stdout_frames_only_and_partial_line_is_dropped_on_eof() {
        let input =
            b"\nnot json\r\n{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"ping\"}\n{\"partial\"";
        let mut output = Vec::new();
        serve_stdio(
            NodeAlignedCatalog,
            ServerInfo::probe(),
            &input[..],
            &mut output,
        )
        .unwrap();
        let text = String::from_utf8(output).unwrap();
        assert!(text.ends_with('\n'));
        assert!(!text.contains("tft-coach"));
        assert!(!text.contains("probe"));
        let mut lines = text.split('\n').collect::<Vec<_>>();
        assert_eq!(lines.pop(), Some(""));
        assert_eq!(lines.len(), 2);
        let parse: Value = serde_json::from_str(lines[0]).unwrap();
        assert_eq!(parse["error"]["code"], -32700);
        assert!(parse["id"].is_null());
        let pong: Value = serde_json::from_str(lines[1]).unwrap();
        assert_eq!(pong["id"], 1);
        assert_eq!(pong["result"], serde_json::json!({}));
        assert!(!text.contains('\r'));
    }
}
