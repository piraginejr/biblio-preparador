# Candidato Windows x64. Não requer Python externo. Não altera política de scripts.
[CmdletBinding()]
param(
  [ValidateSet('Instalar','Abrir','Atualizar','Reverter','Diagnostico','Ativar')][string]$Acao='Abrir',
  [string]$Canal, [string]$Chave, [string]$Fingerprint, [switch]$Ensaio
)
$ErrorActionPreference='Stop'
if (-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'Requer Windows x64 AMD64.' }
$nome=if($Ensaio){'Biblio Preparador Piloto'}else{'Biblio Preparador'}
$raiz=Join-Path $env:LOCALAPPDATA $nome
$extra=@(); if($Ensaio){$extra+= '--ensaio'}
function Chamar([string]$slot,[string]$acao,[string[]]$argumentos){
  $python=Join-Path $slot 'runtime\python\python.exe'
  $script=Join-Path $slot 'installer\operacao.py'
  & $python -B $script $acao @extra @argumentos
  if($LASTEXITCODE -ne 0){throw "Operação recusada: código $LASTEXITCODE"}
}
if($Acao -eq 'Instalar'){
  if(-not $Canal -or -not $Chave -or $Fingerprint -notmatch '^[0-9a-fA-F]{64}$'){throw 'Exige canal, chave pública e fingerprint independente.'}
  $Canal=(Resolve-Path -LiteralPath $Canal).Path
  $Chave=(Resolve-Path -LiteralPath $Chave).Path
  if((Get-FileHash -LiteralPath $Chave -Algorithm SHA256).Hash -ne $Fingerprint){throw 'Chave divergente.'}
  $raw=[IO.File]::ReadAllBytes((Join-Path $Canal 'release.json'))
  $sig=[IO.File]::ReadAllBytes((Join-Path $Canal 'release.sig'))
  if($raw.Length -gt 32MB){throw 'Manifesto muito grande.'}
  $rsa=New-Object Security.Cryptography.RSACryptoServiceProvider
  try {
    $rsa.FromXmlString([IO.File]::ReadAllText($Chave))
    if($rsa.KeySize -lt 2048 -or -not $rsa.VerifyData($raw,[Security.Cryptography.CryptoConfig]::MapNameToOID('SHA256'),$sig)){throw 'Assinatura inválida.'}
  } finally {$rsa.Dispose()}
  $m=[Text.Encoding]::UTF8.GetString($raw)|ConvertFrom-Json
  $esperado=if($Ensaio){'piloto'}else{'operacional'}
  if($m.formato -ne 'biblio-windows-1' -or $m.plataforma -ne 'windows' -or $m.arquitetura -ne 'amd64' -or $m.canal -ne $esperado -or $m.homologado -ne (-not $Ensaio.IsPresent) -or $m.arquivo -ne 'payload.zip' -or $m.bytes -le 0 -or $m.bytes -gt 12GB){throw 'Release incompatível.'}
  $tmp=Join-Path $env:TEMP ('biblio-bootstrap-'+[guid]::NewGuid().ToString('N'))
  [void](New-Item -ItemType Directory -Path $tmp)
  try{
    # Criar cópia local congelada do canal. Python revalida o original antes de instalar.
    $zip=Join-Path $tmp 'payload.zip'
    Copy-Item -LiteralPath (Join-Path $Canal 'payload.zip') -Destination $zip
    if((Get-Item -LiteralPath $zip).Length -ne $m.bytes -or (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $m.sha256){throw 'ZIP divergente.'}
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $z=[IO.Compression.ZipFile]::OpenRead($zip)
    $visto=New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    $soma=[long]0
    try{
      if($z.Entries.Count -gt 100000){throw 'Muitas entradas.'}
      foreach($e in $z.Entries){
        $n=$e.FullName; $soma+=$e.Length
        if($n.Length -gt 220 -or $n -match '[\\:<>"|?*\x00-\x1f]' -or $soma -gt 12GB -or -not $visto.Add($n)){throw 'Caminho, tamanho ou duplicação inválidos.'}
        foreach($seg in $n.Split('/')){
          if(-not $seg -or $seg -match '[. ]$' -or $seg -match '^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)'){throw 'Caminho reservado.'}
        }
        if(-not $m.arquivos.PSObject.Properties[$n]){throw 'Entrada sem inventário.'}
      }
      if($visto.Count -ne @($m.arquivos.PSObject.Properties).Count){throw 'Inventário incompleto.'}
      $dest=Join-Path $tmp 'slot'
      [void](New-Item -ItemType Directory -Path $dest)
      foreach($e in $z.Entries){
        $p=Join-Path $dest $e.FullName
        [void](New-Item -ItemType Directory -Force -Path (Split-Path -Parent $p))
        [IO.Compression.ZipFileExtensions]::ExtractToFile($e,$p,$false)
        if((Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash -ne $m.arquivos.PSObject.Properties[$e.FullName].Value){throw 'Arquivo divergente.'}
      }
    }finally{$z.Dispose()}
    Chamar $dest 'instalar' @('--canal',$Canal,'--chave',$Chave,'--fingerprint',$Fingerprint.ToLowerInvariant())
    # Instalar wrapper fixo, oriundo do slot verificado. O atualizador nunca o troca em uso.
    $wrapper=Join-Path $raiz 'Biblio.ps1'
    if(-not (Test-Path -LiteralPath $wrapper)){
      Copy-Item -LiteralPath (Join-Path $dest 'installer\Biblio.ps1') -Destination $wrapper
    }
    # Ativação faz parte da instalação. Piloto utiliza tarefa separada,
    # sem cadastro/limpeza; a política corporativa pode recusar o registro.
    & $wrapper -Acao Ativar -Ensaio:$Ensaio
    Write-Output "Instalação e ativação automática conferidas." 
  }finally{Remove-Item -LiteralPath $tmp -Recurse -Force}
  exit
}
$estado=Get-Content -LiteralPath (Join-Path $raiz 'current.json') -Raw|ConvertFrom-Json
if($estado.slot -notmatch '^\d+\.\d+\.\d+-[0-9a-f]{64}$'){throw 'Ponteiro inválido.'}
$slot=Join-Path (Join-Path $raiz 'versoes') $estado.slot
if($Acao -eq 'Ativar'){
  $task=$nome+' - Atualizador'
  $existing=Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue

  $wrapper=Join-Path $raiz 'Biblio.ps1'
  $exe=Join-Path $PSHOME 'powershell.exe'
  $arg="-NoProfile -File `"$wrapper`" -Acao Atualizar"
  if($Ensaio){$arg+=' -Ensaio'}
  if($existing){
    if(@($existing.Actions).Count -eq 1 -and $existing.Actions[0].Execute -eq $exe -and $existing.Actions[0].Arguments -eq $arg){return}
    throw 'Tarefa existente divergente preservada.'
  }
  $action=New-ScheduledTaskAction -Execute $exe -Argument $arg
  $trigger=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 15) -RepetitionDuration (New-TimeSpan -Days 3650)
  $logon=New-ScheduledTaskTrigger -AtLogOn -User ([Security.Principal.WindowsIdentity]::GetCurrent().Name)
  $settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew
  Register-ScheduledTask -TaskName $task -Action $action -Trigger @($trigger,$logon) -Settings $settings -Description 'Verifica release assinada, aguarda motor fechado; não toca no acervo.' -User ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -RunLevel Limited
  if(-not (Get-ScheduledTask -TaskName $task -ErrorAction Stop)){throw "Agendamento não confirmado."}
  return
}
Chamar $slot $Acao.ToLowerInvariant() @()
