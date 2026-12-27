Write-Output "DataPilot preflight (read only)"
foreach ($name in @('python','py','git','node','npm.cmd','docker')) {
    if (Get-Command $name -ErrorAction SilentlyContinue) {
        Write-Output "$name version"
        & $name --version
    } else { Write-Output "$name not found" }
}
if (Get-Command py -ErrorAction SilentlyContinue) { py -0p }
Get-CimInstance Win32_ComputerSystem | Select-Object @{Name='RAM_GiB';Expression={[math]::Round($_.TotalPhysicalMemory/1GB,1)}}
Get-PSDrive -PSProvider FileSystem | Select-Object Name, @{Name='Free_GiB';Expression={[math]::Round($_.Free/1GB,1)}}
