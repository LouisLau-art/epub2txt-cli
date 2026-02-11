# epub2txt-cli

Convert an EPUB book into one token-lean TXT file for AI ingestion.

## Features

- Reads chapters in EPUB spine order (stable reading order).
- Removes noisy content by default: TOC/navigation pages, copyright/legal pages, and footnotes/endnotes.
- Keeps chapter titles by default.
- Produces a single UTF-8 TXT file.
- Works as a pure command-line tool (no GUI).

## Requirements

- Python 3.10+
- `ebooklib`
- `beautifulsoup4`
- `lxml`

## Installation

Use your system package manager first when available, then pip if needed.

```bash
pip install ebooklib beautifulsoup4 lxml
```

## Usage

```bash
python epub2txt.py /path/to/book.epub
```

Default output path:

- `/path/to/book.txt`

### Common examples

```bash
# Custom output
python epub2txt.py /path/to/book.epub -o /path/to/output.txt

# Drop chapter titles too (more compact)
python epub2txt.py /path/to/book.epub --no-keep-titles

# Keep footnotes / TOC / copyright pages if needed
python epub2txt.py /path/to/book.epub --keep-footnotes --keep-toc --keep-copyright
```

## CLI options

```text
usage: epub2txt.py [-h] [-o OUTPUT] [--no-keep-titles] [--keep-footnotes]
                   [--keep-copyright] [--keep-toc]
                   [--min-line-len MIN_LINE_LEN]
                   [input]
```

- `input`: path to EPUB. If omitted, the tool picks the first `.epub` in current directory.
- `-o, --output`: output TXT path.
- `--no-keep-titles`: remove chapter titles from output.
- `--keep-footnotes`: keep footnotes/endnotes.
- `--keep-copyright`: keep legal/copyright pages.
- `--keep-toc`: keep TOC/navigation pages.
- `--min-line-len`: drop lines shorter than this value after normalization (default `2`).

## Notes

- Output is optimized for lower token cost, not for human-friendly typography.
- Different EPUB structures vary; if needed, tune flags for your dataset.

## License

MIT
