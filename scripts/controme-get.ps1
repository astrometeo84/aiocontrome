<#
.SYNOPSIS
    Controme-JSON-API abfragen, ohne dass Zugangsdaten in Kommandozeile oder History landen.

.DESCRIPTION
    Läuft auf dem Maintainer-PC (Windows, im Heimnetz), nie im Dev-Container oder in CI.

    Die Zugangsdaten werden in der Konsole abgefragt (Read-Host, Passwort verdeckt) oder kommen – falls eingerichtet – aus einem
    SecretManagement-Tresor. Sie werden curl.exe als Konfiguration über stdin übergeben
    ("curl.exe -K -"). Sie stehen damit weder in der Prozessliste noch in der
    PowerShell-History, das nachträgliche Aufräumen entfällt.

    Die Antwort wird mit "curl.exe -o" als Datei gespeichert (Bytes unverändert, keine
    UTF-16-Umwandlung durch PowerShell) und kann direkt an pseudonymize.py gehen.

    Hinweis: Der Mini-Server kann nur HTTP. Im lokalen Netz werden die Zugangsdaten deshalb
    trotzdem unverschlüsselt übertragen – das kann kein Skript ändern.

.PARAMETER Path
    API-Pfad ohne führenden Schrägstrich, z. B. "get/json/v1/1/temps/".
    Erlaubt sind nur "get/json/v1/..." und (mit -Write) "set/json/v1/...".

.PARAMETER OutFile
    Zieldatei für die Antwort. Wird nur mit -Force überschrieben.

.PARAMETER Ip
    Adresse des Mini-Servers. Standard: Umgebungsvariable CONTROME_IP, sonst Abfrage.

.PARAMETER Auth
    Basic Auth mitsenden (nötig für room_details/).

.PARAMETER NoCredential
    Ausdrücklich ohne Zugangsdaten abfragen (z. B. Test "room_details ohne Anmeldung").

.PARAMETER Write
    Schreibaufruf (POST an set/json/v1/...). Zugangsdaten gehen als Formularfelder
    user/password mit. Vor dem Senden wird nachgefragt.

.PARAMETER Field
    Weitere Formularfelder für -Write, z. B. @{ name = "wert" }.
    Die Feldnamen stehen im Skill controme-api bzw. im Live-Test-Plan.

.PARAMETER Prompt
    Zugangsdaten immer neu abfragen, auch wenn ein Tresor-Eintrag existiert
    (z. B. für den Test mit absichtlich falschem Passwort).

.PARAMETER SaveToVault
    Eingegebene Zugangsdaten im SecretManagement-Tresor speichern.

.PARAMETER SecretName
    Name des Tresor-Eintrags. Standard: ContromeApi.

.PARAMETER Headers
    Antwort-Kopfzeilen zusätzlich in "<OutFile>.headers.txt" speichern.

.PARAMETER Force
    Vorhandene Zieldatei überschreiben.

.EXAMPLE
    .\controme-get.ps1 -Path "get/json/v1/1/temps/" -OutFile temps.json

.EXAMPLE
    .\controme-get.ps1 -Path "get/json/v1/1/room_details/" -Auth -OutFile room_details.json

.EXAMPLE
    .\controme-get.ps1 -Path "get/json/v1/1/room_details/" -Auth -Prompt -Headers -OutFile rd_falsch.txt
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Path,
    [Parameter(Mandatory = $true)][string]$OutFile,
    [string]$Ip = $env:CONTROME_IP,
    [switch]$Auth,
    [switch]$NoCredential,
    [switch]$Write,
    [hashtable]$Field = @{},
    [switch]$Prompt,
    [switch]$SaveToVault,
    [string]$SecretName = 'ContromeApi',
    [switch]$Headers,
    [switch]$Force
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function ConvertTo-CurlValue {
    param([Parameter(Mandatory = $true)][AllowEmptyString()][string]$Value)
    if ($Value -match "[`r`n]") {
        throw 'Zeilenumbrüche in Werten werden nicht unterstützt.'
    }
    # curl-Konfiguration: Wert in Anführungszeichen, \ und " escapen.
    return '"' + ($Value -replace '\\', '\\' -replace '"', '\"') + '"'
}

function Get-ContromeCredential {
    if (-not $Prompt -and (Get-Command -Name Get-Secret -ErrorAction SilentlyContinue)) {
        try {
            $stored = Get-Secret -Name $SecretName -ErrorAction Stop
            if ($stored -is [System.Management.Automation.PSCredential]) {
                Write-Host "Zugangsdaten aus dem Tresor ($SecretName)."
                return $stored
            }
        } catch {
            # kein Eintrag oder Tresor gesperrt -> normal abfragen
        }
    }
    # Abfrage direkt in der Konsole (kein Fenster, das hinter anderen verschwinden kann).
    # Read-Host-Eingaben landen nicht in der PowerShell-History; das Passwort wird nicht angezeigt.
    Write-Host 'Controme-Zugangsdaten eingeben:'
    $name = Read-Host -Prompt '  Benutzer'
    if ([string]::IsNullOrWhiteSpace($name)) { throw 'Abgebrochen (kein Benutzer).' }
    $secure = Read-Host -Prompt '  Passwort' -AsSecureString
    $entered = New-Object System.Management.Automation.PSCredential($name.Trim(), $secure)
    if ($SaveToVault) {
        if (-not (Get-Command -Name Set-Secret -ErrorAction SilentlyContinue)) {
            throw 'SecretManagement ist nicht installiert (Modul Microsoft.PowerShell.SecretManagement).'
        }
        Set-Secret -Name $SecretName -Secret $entered
        Write-Host "Im Tresor gespeichert als $SecretName."
    }
    return $entered
}

# --- Eingaben prüfen ---------------------------------------------------------------------------
$Path = $Path.Trim().TrimStart('/')
if ($Path -match '^api/') {
    throw 'Die interne API /api/v1/ ist deaktiviert und wird nicht verwendet.'
}
if ($Path -match '^set/json/v1/') {
    if (-not $Write) { throw 'Schreibpfad (set/...): nur mit -Write.' }
} elseif ($Path -match '^get/json/v1/') {
    if ($Write) { throw '-Write passt nicht zu einem get/...-Pfad.' }
    if ($Field.Count -gt 0) { throw '-Field ist nur mit -Write erlaubt.' }
} else {
    throw 'Pfad muss mit get/json/v1/ oder set/json/v1/ beginnen.'
}
if ($Auth -and $Write) { throw '-Auth ist für Lesezugriffe; Schreibaufrufe senden die Zugangsdaten als Formularfelder.' }
if ($NoCredential -and ($Auth -or $Prompt -or $SaveToVault)) {
    throw '-NoCredential schließt -Auth, -Prompt und -SaveToVault aus.'
}

if ([string]::IsNullOrWhiteSpace($Ip)) { $Ip = Read-Host 'Adresse des Mini-Servers (IP)' }
$Ip = $Ip.Trim()
if ($Ip -notmatch '^[A-Za-z0-9.\-]+(:\d+)?$') { throw "Ungültige Adresse: $Ip" }

$target = [System.IO.Path]::GetFullPath((Join-Path -Path (Get-Location) -ChildPath $OutFile))
$headerFile = "$target.headers.txt"
foreach ($f in @($target) + $(if ($Headers) { @($headerFile) } else { @() })) {
    if ((Test-Path -LiteralPath $f) -and -not $Force) {
        throw "Datei existiert schon: $f (mit -Force überschreiben)."
    }
}

$url = "http://$Ip/$Path"

if ($Write) {
    Write-Host "SCHREIBAUFRUF: POST $url"
    foreach ($k in $Field.Keys) { Write-Host "  $k = $($Field[$k])" }
    $answer = Read-Host 'Wirklich senden? Zum Bestätigen "ja" eingeben'
    if ($answer -ne 'ja') { Write-Host 'Nicht gesendet.'; return }
}

# --- curl-Konfiguration (geht nur über stdin, nie in die Kommandozeile) ----------------------
$config = New-Object System.Collections.Generic.List[string]
$user = $null
$password = $null
try {
    if (($Auth -or $Write) -and -not $NoCredential) {
        $cred = Get-ContromeCredential
        $user = $cred.UserName
        $password = $cred.GetNetworkCredential().Password
        $cred = $null
        if ($user -match ':') { throw 'Benutzername mit Doppelpunkt ist für Basic Auth nicht möglich.' }
        if ($Auth) {
            $config.Add('user = ' + (ConvertTo-CurlValue "${user}:${password}"))
        }
        if ($Write) {
            $config.Add('data-urlencode = ' + (ConvertTo-CurlValue "user=$user"))
            $config.Add('data-urlencode = ' + (ConvertTo-CurlValue "password=$password"))
        }
    }
    foreach ($k in $Field.Keys) {
        $config.Add('data-urlencode = ' + (ConvertTo-CurlValue "$k=$($Field[$k])"))
    }

    $curlArgs = @('-sS', '-K', '-', '--max-time', '20', '-o', $target,
        '-w', '%{http_code}|%{content_type}|%{size_download}')
    if ($Headers) { $curlArgs += @('-D', $headerFile) }
    $curlArgs += $url

    # stdin als UTF-8 ohne BOM (Windows PowerShell 5.1 nimmt sonst ASCII).
    $previousEncoding = $OutputEncoding
    $OutputEncoding = New-Object System.Text.UTF8Encoding($false)
    try {
        $result = ($config -join "`n") | & curl.exe @curlArgs
        $curlExit = $LASTEXITCODE
    } finally {
        $OutputEncoding = $previousEncoding
    }
} finally {
    # Klartext so früh wie möglich verwerfen.
    $config.Clear()
    $user = $null
    $password = $null
}

if ($curlExit -ne 0) {
    throw "curl.exe meldet Fehler $curlExit (z. B. 7 = keine Verbindung, 28 = Zeitüberschreitung)."
}

$parts = "$result".Split('|')
$status = $parts[0]
$type = if ($parts.Count -gt 1 -and $parts[1]) { $parts[1] } else { '-' }
$size = if ($parts.Count -gt 2) { $parts[2] } else { '?' }

Write-Host ''
Write-Host "Status:   $status"
Write-Host "Typ:      $type"
Write-Host "Größe:    $size Bytes"
Write-Host "Datei:    $target"
if ($Headers) { Write-Host "Kopf:     $headerFile" }
if ($type -like 'text/html*' -and $Path -like 'get/*') {
    Write-Host 'Hinweis:  HTML statt JSON (Fehlerseite?) – pseudonymize.py überspringt die Datei.'
}
Write-Host ''
Write-Host 'Die Datei enthält echte Daten: vor dem Weitergeben pseudonymize.py und --check ausführen.'
