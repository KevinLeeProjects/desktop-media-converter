# Desktop Media Converter

Drop a folder of mixed files into a desktop queue and choose an output format for each type. The Python engine checks file signatures before extensions, so a PNG saved with a `.jpg` name can still be recognized. Existing filenames get a numbered suffix when a conversion would overwrite them.

## Run locally

Use Python 3.11 or 3.12. From the project directory on Windows, run these commands in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

For a shortcut-based installation, `setup.ps1` creates a separate environment under `%LOCALAPPDATA%\BipoConverter` and adds Desktop and Start menu shortcuts. Keep the checkout in place if you use them.

## What to try

| Input | Example output | Implementation |
| --- | --- | --- |
| HEIC, PNG or JPEG | WebP or PDF | Pillow and pillow-heif |
| PDF | Page images or extracted text | PyMuPDF |
| CSV or tabular JSON | XLSX | Python data readers and openpyxl |
| MP4 or MOV | GIF or an MP3 audio track | FFmpeg |

Available targets depend on the input. Text extraction relies on embedded text, so scanned pages may produce empty results. Document conversions can change layout. The optional URL workflow uses yt-dlp and requires a network connection.

## Project structure

- [app.py](app.py) builds the PySide6 interface and coordinates the conversion queue.
- [engine.py](engine.py) detects formats, lists compatible targets and writes output files.
- [ytdl.py](ytdl.py) handles media URLs separately from local files.

Run `python -m unittest discover -s tests` to check file detection, output naming and tabular conversion.
