Set-Location "g:\60 AllProgram\07_监小盒"
$py = ".venv\Scripts\python.exe"
$script = "tasks\5.2-intake-panel\check_syntax.py"
$output = Invoke-Expression "$py $script"
Write-Output $output
