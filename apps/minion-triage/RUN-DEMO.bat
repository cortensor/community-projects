@echo off
setlocal
cd /d "%~dp0"

echo ============================================================================
echo   MinionTriage - Cortensor Hackathon #5 (OpenMinion 0.1 Python SDK Demo)
echo ============================================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found at .venv\
    echo Run the following setup commands first:
    echo   python -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
    echo   .venv\Scripts\python.exe -m pip install -e . --no-deps
    pause
    exit /b 1
)

echo [1/2] Checking OpenMinion 0.1.24 SDK ^& configured providers...
".venv\Scripts\python.exe" -m minion_triage.cli doctor
echo.

set "PROVIDER=%~1"
if "%PROVIDER%"=="" set "PROVIDER=gemini"

echo [2/2] Running LIVE MinionTriage on provider=%PROVIDER% (--approve-write)...
echo   Workflow Stages:
echo     1. Stage 1 - Agent.run_stream() + READ_ONLY @tool + forced_tools
echo     2. Stage 2 - Bounded subagent() -^> ReproPlan
echo     3. Stage 3 - Handoff + WRITE_SAFE @tool + ActionPolicy (allow_once)
echo     4. Stage 4 - APIRuntime.submit_turn() -^> TurnChunk stream + Telemetry
echo.

".venv\Scripts\python.exe" -m minion_triage.cli run fixtures\issues\issue_proration_zero_days.json ^
    --repo fixtures\sample-repo ^
    --output-dir output\demo-live ^
    --timeout 240 ^
    --provider %PROVIDER% ^
    --approve-write
if errorlevel 1 (
    echo [WARN] Live run exited with error %errorlevel%.
    exit /b %errorlevel%
)

echo.
echo ============================================================================
echo   Live Gemini Demo Complete! Output files saved to:
echo     output\demo-live\triage-issue-418.md
echo     output\demo-live\telemetry-issue-418.json
echo     output\demo-live\tests\test_repro_issue_418_proration.py
echo ============================================================================
