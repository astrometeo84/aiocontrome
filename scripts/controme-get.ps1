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
    UTF-16-Umwandlung durch PowerShell). Sie enthält echte Daten und wird nicht weitergegeben;
    geteilt wird nur die Ausgabe von compare_live.py (Skill live-test-plan).

    Die Ausgabe nennt weder die Adresse des Mini-Servers noch volle lokale Pfade. Ausnahme:
    Einen falsch geschriebenen Parameter meldet PowerShell selbst, bevor das Skript startet;
    diese Meldung kann den Skriptpfad und die Aufrufzeile enthalten.
    Exit-Code: 0 = Antwort gespeichert oder Schreibaufruf nicht bestätigt, 1 = Abbruch.

    Hinweis: Der Mini-Server kann nur HTTP. Im lokalen Netz werden die Zugangsdaten deshalb
    trotzdem unverschlüsselt übertragen – das kann kein Skript ändern.

.PARAMETER Path
    API-Pfad ohne führenden Schrägstrich, z. B. "get/json/v1/1/temps/".
    Erlaubt sind nur "get/json/v1/..." und (mit -Write) "set/json/v1/...".

.PARAMETER OutFile
    Zieldatei für die Antwort, relativ zum aktuellen Ordner. Wird nur mit -Force überschrieben.

.PARAMETER Ip
    Adresse des Mini-Servers. Standard: Umgebungsvariable CONTROME_IP, sonst Abfrage.

.PARAMETER Auth
    Basic Auth mitsenden. Für Lesezugriffe nicht nötig, auch nicht für room_details/.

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
    (z. B. für den Test mit absichtlich falschem Passwort). Nur zusammen mit -Auth oder -Write.

.PARAMETER SaveToVault
    Eingegebene Zugangsdaten im SecretManagement-Tresor speichern. Nur zusammen mit -Auth oder
    -Write.

.PARAMETER SecretName
    Name des Tresor-Eintrags. Standard: ContromeApi.

.PARAMETER Headers
    Antwort-Kopfzeilen zusätzlich in "<OutFile>.headers.txt" speichern.

.PARAMETER Force
    Vorhandene Zieldatei überschreiben.

.EXAMPLE
    .\controme-get.ps1 -Path "get/json/v1/1/temps/" -OutFile temps.json

.EXAMPLE
    .\controme-get.ps1 -Path "get/json/v1/1/room_details/" -OutFile room_details.json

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

# Eigene Meldungen sind an dieser Markierung in Exception.Data erkennbar (siehe trap).
$ownMessageMark = 'ContromeGetMessage'

function Stop-WithMessage {
    param([Parameter(Mandatory = $true)][string]$Message)
    $exception = New-Object System.InvalidOperationException($Message)
    $exception.Data[$ownMessageMark] = $true
    throw $exception
}

# Ersetzt die Standard-Fehleranzeige: Sie würde den vollen Skriptpfad und die Codezeile zeigen.
# Eigene Meldungen erscheinen vollständig. Von allen anderen Fehlern nur der Typ, weil ihr Text
# die Adresse oder Pfade enthalten kann.
trap {
    $exception = $_.Exception
    if ($exception.Data.Contains($ownMessageMark)) {
        Write-Host "Abbruch: $($exception.Message)" -ForegroundColor Red
    } else {
        Write-Host "Abbruch: Unerwarteter Fehler ($($exception.GetType().FullName))." -ForegroundColor Red
    }
    exit 1
}

function Get-CurlErrorText {
    param([Parameter(Mandatory = $true)][int]$Code)
    switch ($Code) {
        3 { return 'ungültige URL' }
        6 { return 'Name nicht auflösbar' }
        7 { return 'keine Verbindung' }
        23 { return 'Antwort konnte nicht gespeichert werden, z. B. Ordner fehlt' }
        28 { return 'Zeitüberschreitung' }
        52 { return 'leere Antwort' }
        56 { return 'Verbindung beim Empfang abgebrochen' }
        default { return 'Bedeutung siehe curl-Dokumentation' }
    }
}

function ConvertTo-CurlValue {
    param([Parameter(Mandatory = $true)][AllowEmptyString()][string]$Value)
    if ($Value -match "[`r`n]") {
        Stop-WithMessage 'Zeilenumbrüche in Werten werden nicht unterstützt.'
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
    if ([string]::IsNullOrWhiteSpace($name)) { Stop-WithMessage 'Abgebrochen (kein Benutzer).' }
    $secure = Read-Host -Prompt '  Passwort' -AsSecureString
    $entered = New-Object System.Management.Automation.PSCredential($name.Trim(), $secure)
    if ($SaveToVault) {
        if (-not (Get-Command -Name Set-Secret -ErrorAction SilentlyContinue)) {
            Stop-WithMessage 'SecretManagement ist nicht installiert (Modul Microsoft.PowerShell.SecretManagement).'
        }
        Set-Secret -Name $SecretName -Secret $entered
        Write-Host "Im Tresor gespeichert als $SecretName."
    }
    return $entered
}

# --- Eingaben prüfen ---------------------------------------------------------------------------
$Path = $Path.Trim().TrimStart('/')
if ($Path -match '^api/') {
    Stop-WithMessage 'Die interne API /api/v1/ ist deaktiviert und wird nicht verwendet.'
}
if ($Path -match '^set/json/v1/') {
    if (-not $Write) { Stop-WithMessage 'Schreibpfad (set/...): nur mit -Write.' }
} elseif ($Path -match '^get/json/v1/') {
    if ($Write) { Stop-WithMessage '-Write passt nicht zu einem get/...-Pfad.' }
    if ($Field.Count -gt 0) { Stop-WithMessage '-Field ist nur mit -Write erlaubt.' }
} else {
    Stop-WithMessage 'Pfad muss mit get/json/v1/ oder set/json/v1/ beginnen.'
}
if ($Auth -and $Write) { Stop-WithMessage '-Auth ist für Lesezugriffe; Schreibaufrufe senden die Zugangsdaten als Formularfelder.' }
if ($NoCredential -and ($Auth -or $Prompt -or $SaveToVault)) {
    Stop-WithMessage '-NoCredential schließt -Auth, -Prompt und -SaveToVault aus.'
}
if (($Prompt -or $SaveToVault) -and -not ($Auth -or $Write)) {
    Stop-WithMessage '-Prompt und -SaveToVault wirken nur zusammen mit -Auth oder -Write.'
}

if ([string]::IsNullOrWhiteSpace($Ip)) { $Ip = Read-Host 'Adresse des Mini-Servers (IP)' }
$Ip = $Ip.Trim()
if ($Ip -notmatch '^[A-Za-z0-9.\-]+(:\d+)?$') { Stop-WithMessage 'Ungültige Adresse.' }

if ([System.IO.Path]::IsPathRooted($OutFile)) {
    Stop-WithMessage '-OutFile bitte relativ zum aktuellen Ordner angeben, z. B. "temp\antwort.json".'
}
$target = [System.IO.Path]::GetFullPath((Join-Path -Path (Get-Location) -ChildPath $OutFile))
$headerFile = "$target.headers.txt"
foreach ($f in @($target) + $(if ($Headers) { @($headerFile) } else { @() })) {
    if ((Test-Path -LiteralPath $f) -and -not $Force) {
        Stop-WithMessage "Datei existiert schon: $([System.IO.Path]::GetFileName($f)) (mit -Force überschreiben)."
    }
}

$url = "http://$Ip/$Path"

if ($Write) {
    Write-Host "SCHREIBAUFRUF: POST /$Path"
    foreach ($k in $Field.Keys) { Write-Host "  $k = $($Field[$k])" }
    $answer = Read-Host 'Wirklich senden? Zum Bestätigen "ja" eingeben'
    if ($answer -ne 'ja') { Write-Host 'Nicht gesendet.'; exit 0 }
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
        if ($user -match ':') { Stop-WithMessage 'Benutzername mit Doppelpunkt ist für Basic Auth nicht möglich.' }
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

    # -s ohne -S: curl-Fehlertexte können die Adresse enthalten. Kein 2>$null, das kann in Windows
    # PowerShell 5.1 mit ErrorActionPreference = Stop selbst einen Abbruch auslösen.
    # -q (muss zuerst stehen): keine .curlrc lesen, sie könnte die Fehlertexte wieder einschalten.
    $curlArgs = @('-q', '-s', '-K', '-', '--max-time', '20', '-o', $target,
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
    Stop-WithMessage "curl.exe meldet Fehler $curlExit ($(Get-CurlErrorText -Code $curlExit))."
}

$parts = "$result".Split('|')
$status = $parts[0]
$type = if ($parts.Count -gt 1 -and $parts[1]) { $parts[1] } else { '-' }
$size = if ($parts.Count -gt 2) { $parts[2] } else { '?' }

Write-Host ''
Write-Host "Status:   $status"
Write-Host "Typ:      $type"
Write-Host "Größe:    $size Bytes"
Write-Host "Datei:    $([System.IO.Path]::GetFileName($target))"
if ($Headers) { Write-Host "Kopf:     $([System.IO.Path]::GetFileName($headerFile))" }
if ($type -like 'text/html*' -and $Path -like 'get/*') {
    Write-Host 'Hinweis:  HTML statt JSON (Fehlerseite?).'
}
Write-Host ''
Write-Host 'Die Datei enthält echte Daten: nicht weitergeben, nur die Ausgabe von compare_live.py teilen.'
