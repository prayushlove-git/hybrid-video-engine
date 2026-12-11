param(
    [int]$Port = 3425,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Command
)

$client = New-Object System.Net.Sockets.TcpClient
try {
    $iar = $client.BeginConnect("127.0.0.1", $Port, $null, $null)
    if (-not $iar.AsyncWaitHandle.WaitOne(1000, $false)) {
        throw "timeout"
    }
    $client.EndConnect($iar)
} catch {
    Write-Error "Magpie gateway is not listening on 127.0.0.1:$Port. Start magpie first."
    exit 1
} finally {
    $client.Dispose()
}

$baseUrl = "http://127.0.0.1:$Port"
$magpieKey = if ($env:MAGPIE_API_KEY) { $env:MAGPIE_API_KEY } else { "magpie" }
$env:GOOGLE_GEMINI_BASE_URL = $baseUrl
$env:GEMINI_API_KEY = $magpieKey
$env:ANTHROPIC_BASE_URL = $baseUrl
$env:ANTHROPIC_API_KEY = $magpieKey
$env:OPENAI_BASE_URL = "$baseUrl/v1"
$env:OPENAI_API_KEY = $magpieKey

if ($Command -and $Command.Count -gt 0) {
    $exe = $Command[0]
    $rest = if ($Command.Count -gt 1) { $Command[1..($Command.Count - 1)] } else { @() }
    & $exe @rest
    exit $LASTEXITCODE
}

Write-Output "Magpie gateway env active for current session: $baseUrl"
