# PhishCheck on Windows 11: step by step

Use **PowerShell** (Start menu, type "PowerShell"). Run one block at a time and check that it worked before moving on.

## 1. Check Python (needs 3.11 or newer)

```powershell
py --version
```

- If it prints `Python 3.11`, `3.12` or `3.13`, go to step 2.
- If it says "not recognized" or shows 3.10 or older: install Python 3.12 from python.org, **tick "Add python.exe to PATH"** on the first installer screen, then close and reopen PowerShell.

## 2. Unzip the project and open the folder

Unzip `phishcheck.zip` to your Desktop, then:

```powershell
cd $HOME\Desktop\phishcheck
dir
```

You should see `phishcheck.py`, `phishtools.py`, `samples`, `rules` and so on. If you see only one `phishcheck` folder inside, run `cd phishcheck` once more.

## 3. Create the virtual environment and install

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
```

If you get *"running scripts is disabled on this system"*, run this once and then activate again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
.venv\Scripts\Activate.ps1
```

Your prompt now starts with `(.venv)`. Then:

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
openminion --version
```

## 4. Test without any model (proves the install works)

```powershell
python -m pytest -q
python phishcheck.py samples --offline
```

Expected: `16 passed`, then 3 phishing and 1 likely safe.

## 5. Connect a model

These two lines keep OpenMinion's files inside the project folder. **Run them every time you open a new PowerShell window**, together with the key line below.

```powershell
$env:OPENMINION_HOME = (Get-Location).Path
$env:OPENMINION_DATA_ROOT = "$((Get-Location).Path)\.openminion"
```

Set your key **in PowerShell only**. Never paste it into chat, a file you commit, or the video.

| Provider | Key line | Setup command |
|---|---|---|
| **Groq (what we used)** | `$env:GROQ_API_KEY = "your-key"` | `openminion setup --provider groq --model openai/gpt-oss-120b --no-chat` |
| Gemini (slow for us, see FINDINGS_LOG R10) | `$env:GEMINI_API_KEY = "your-key"` | `openminion setup --provider gemini --model gemini-3.6-flash --no-chat` |
| Cortensor Portal (untested) | `$env:CORTENSOR_API_KEY = "your-key"` | `openminion setup --provider cortensor-portal --model oss-20b --no-chat` |

Free keys: Groq at console.groq.com/keys (no card). Cerebras now needs a payment method. Our new Groq key got a 404 for `llama-3.3-70b-versatile`; `openai/gpt-oss-120b` worked.

Then turn off the hidden fact-extraction call (one fewer model call per email). Run this **after** every `setup`:

```powershell
python scripts\disable_fact_extraction.py
```

Run only the row for your provider. Setup writes `.openminion\agents.json`, which stores the *name* of the environment variable, not the key itself.

## 6. First real run

```powershell
python phishcheck.py samples\01-bank-alert.eml
```

Then all four:

```powershell
python phishcheck.py samples --pause 60
```

(`--pause 60` waits between emails, so a free tier's per-minute limit isn't hit.)

Reports are in the `reports` folder. Open `reports\TRIAGE_SUMMARY.md` in VS Code or Notepad.

**If anything fails, copy the exact error text and send it back.** Every real problem goes into `docs/FINDINGS_LOG.md` and becomes part of the submission.

## Common problems

| You see | Fix |
|---|---|
| `py` not recognized | Reinstall Python with "Add to PATH" ticked, then reopen PowerShell |
| `No module named openminion` | The venv isn't active: run `.venv\Scripts\Activate.ps1` |
| A provider error mentioning 401 / unauthorized | The key line was not run in *this* window, or there is a typo in the key |
| 413 / 429 / "rate limit" / "tokens per minute" | You're on a free tier. Wait 60 seconds and run one email at a time. Note it in the findings log |
| Garbled characters in the console | Harmless. The reports are saved as UTF-8 and display correctly in an editor |
