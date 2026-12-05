//! Framing stdio giống `ReadBuffer` của SDK Node 1.32.2: mỗi thông điệp là một dòng
//! UTF-8, kết thúc bằng `\n`. `\r` cuối dòng bị bỏ. Không dùng header `Content-Length`.

/// Cùng giới hạn với `STDIO_DEFAULT_MAX_BUFFER_SIZE` trong SDK (10 MiB).
pub const DEFAULT_MAX_BUFFER_SIZE: usize = 10 * 1024 * 1024;

#[derive(Debug, PartialEq, Eq)]
pub enum Frame {
    Line(String),
    InvalidUtf8,
}

#[derive(Debug, PartialEq, Eq)]
pub enum FrameError {
    /// Buffer vượt giới hạn. Buffer bị xóa, chunk gây tràn không được tách frame.
    TooLarge { limit: usize },
}

#[derive(Debug)]
pub struct FrameBuffer {
    buf: Vec<u8>,
    max: usize,
}

impl FrameBuffer {
    pub fn new() -> Self {
        Self::with_limit(DEFAULT_MAX_BUFFER_SIZE)
    }

    pub fn with_limit(max: usize) -> Self {
        Self {
            buf: Vec::new(),
            max,
        }
    }

    pub fn push(&mut self, chunk: &[u8]) -> Result<Vec<Frame>, FrameError> {
        let new_size = self.buf.len().saturating_add(chunk.len());
        if new_size > self.max {
            self.buf.clear();
            return Err(FrameError::TooLarge { limit: self.max });
        }
        self.buf.extend_from_slice(chunk);
        Ok(self.drain_lines())
    }

    /// Phần còn lại chưa có newline. Gọi khi stdin đóng: phần này bị bỏ, không thành frame.
    pub fn discard_partial(&mut self) -> bool {
        let pending = !self.buf.is_empty();
        self.buf.clear();
        pending
    }

    fn drain_lines(&mut self) -> Vec<Frame> {
        let mut frames = Vec::new();
        while let Some(idx) = self.buf.iter().position(|byte| *byte == b'\n') {
            let mut line: Vec<u8> = self.buf.drain(..=idx).collect();
            line.pop();
            if line.last() == Some(&b'\r') {
                line.pop();
            }
            match String::from_utf8(line) {
                Ok(text) => frames.push(Frame::Line(text)),
                Err(_) => frames.push(Frame::InvalidUtf8),
            }
        }
        frames
    }
}

impl Default for FrameBuffer {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn splits_on_newline_and_strips_cr() {
        let mut buf = FrameBuffer::new();
        assert!(buf.push(b"{\"a\":1}").unwrap().is_empty());
        let frames = buf.push(b"\r\n{\"b\":2}\n").unwrap();
        assert_eq!(
            frames,
            vec![
                Frame::Line("{\"a\":1}".to_string()),
                Frame::Line("{\"b\":2}".to_string())
            ]
        );
    }

    #[test]
    fn eof_discards_partial_line() {
        let mut buf = FrameBuffer::new();
        assert!(buf.push(b"{\"jsonrpc\":\"2.0\"").unwrap().is_empty());
        assert!(buf.discard_partial());
        assert!(!buf.discard_partial());
    }

    #[test]
    fn overflow_clears_buffer_without_emitting_a_partial_line() {
        let mut buf = FrameBuffer::with_limit(8);
        assert!(buf.push(b"abcdef").unwrap().is_empty());
        let err = buf.push(b"ghij\n").unwrap_err();
        assert_eq!(err, FrameError::TooLarge { limit: 8 });
        assert!(buf.push(b"ok\n").unwrap() == vec![Frame::Line("ok".to_string())]);
    }

    #[test]
    fn invalid_utf8_is_its_own_frame() {
        let mut buf = FrameBuffer::new();
        let frames = buf.push(b"\xff\n").unwrap();
        assert_eq!(frames, vec![Frame::InvalidUtf8]);
    }

    #[test]
    fn multi_byte_utf8_split_across_chunks_reconstructs_line() {
        let mut buf = FrameBuffer::new();
        let msg = "{\"method\":\"ping\",\"note\":\"Vàng 50 • 🎯\"}\n".as_bytes();
        let split_at = msg.iter().position(|b| *b >= 0x80).unwrap() + 1;
        assert!(buf.push(&msg[..split_at]).unwrap().is_empty());
        let frames = buf.push(&msg[split_at..]).unwrap();
        assert_eq!(
            frames,
            vec![Frame::Line("{\"method\":\"ping\",\"note\":\"Vàng 50 • 🎯\"}".to_string())]
        );
    }
}
