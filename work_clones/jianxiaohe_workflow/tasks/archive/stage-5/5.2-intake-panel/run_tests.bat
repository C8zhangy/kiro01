@echo off
cd /d "g:\60 AllProgram\07_监小盒"
".venv\Scripts\python.exe" -m pytest tests\test_panel_sample_intake.py -v --tb=short --no-header 2>&1
