# Tests

Standalone scripts, not pytest. Run from the repository root (PowerShell):

```powershell
pip install -r requirements.txt -r requirements-dev.txt
Get-ChildItem tests\test_*.py | ForEach-Object { python $_.FullName }
```

Exit code 0 means a script passed. FFmpeg is needed for the full run.
