use std::io::{self, Write};

use serde::Serialize;
use serde_json::ser;

pub(crate) fn pretty(value: &impl Serialize) -> String {
    let mut bytes = Vec::new();
    let mut serializer =
        ser::Serializer::with_formatter(&mut bytes, NodePretty(ser::PrettyFormatter::new()));
    value
        .serialize(&mut serializer)
        .expect("serializable JSON value");
    String::from_utf8(bytes).expect("JSON is UTF-8")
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
