use std::fs::File;
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::thread;

fn footer(path: &str) -> io::Result<Vec<u8>> {
    let mut file = File::open(path)?;
    let mut magic = [0; 4];
    file.read_exact(&mut magic)?;
    let end = file.seek(SeekFrom::End(-8))?;
    let mut trailer = [0; 8];
    file.read_exact(&mut trailer)?;
    let size = u32::from_le_bytes(trailer[..4].try_into().unwrap());
    if &magic != b"PAR1" || &trailer[4..] != b"PAR1"
        || size == 0 || size > 8 * 1024 * 1024 || end < u64::from(size) + 4 {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "invalid or oversized Parquet footer"));
    }
    file.seek(SeekFrom::Start(end - u64::from(size)))?;
    let mut body = vec![0; size as usize];
    file.read_exact(&mut body)?;
    Ok(body)
}

fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let paths: Vec<_> = input.split_terminator('\0').collect();
    let mut output = io::BufWriter::new(io::stdout().lock());
    // Striped assignment lets the consumer restore file order without sorting.
    // Rendezvous channels limit each worker to one pending footer.
    let workers = paths.len().min(4);
    thread::scope(|scope| -> io::Result<()> {
        let mut readers = Vec::new();
        for offset in 0..workers {
            let (tx, rx) = std::sync::mpsc::sync_channel(0);
            readers.push(rx);
            let files = paths.iter().skip(offset).step_by(workers);
            scope.spawn(move || {
                for file in files {
                    if tx.send(footer(file)).is_err() {
                        break;
                    }
                }
            });
        }
        for (index, path) in paths.iter().enumerate() {
            let bytes = readers[index % workers]
                .recv()
                .map_err(io::Error::other)?
                .map_err(|e| io::Error::new(e.kind(), format!("{path}: {e}")))?;
            output.write_all(&(bytes.len() as u32).to_le_bytes())?;
            output.write_all(&bytes)?;
        }
        output.flush()
    })
}
