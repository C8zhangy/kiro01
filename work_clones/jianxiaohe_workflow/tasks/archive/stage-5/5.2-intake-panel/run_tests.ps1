Set-Location "g:\60 AllProgram\07_监小盒"
$py = ".venv\Scripts\python.exe"
$args_list = @("-m", "pytest", "tests\test_panel_sample_intake.py", "-v", "--tb=short", "--no-header")
$output = & $py $args_list 2>&1
$output | ForEach-Object { Write-Output $_ }
