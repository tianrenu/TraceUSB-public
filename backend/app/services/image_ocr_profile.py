from __future__ import annotations


IMAGE_OCR_TOOL_NAME = "image_ocr_analyze"
IMAGE_OCR_ENGINE_SCHEMA = "traceusb.image_ocr_engine.v1"
IMAGE_OCR_ANALYSIS_SCHEMA = "traceusb.image_ocr_analysis.v1"

IMAGE_OCR_TIMEOUT_SECONDS = 45
IMAGE_OCR_MAX_OUTPUT_BYTES = 4 * 1024 * 1024
IMAGE_OCR_MAX_IMAGE_BYTES = 32 * 1024 * 1024
IMAGE_OCR_MAX_IMAGE_DIMENSION = 10_000
IMAGE_OCR_MAX_PIXELS = 40_000_000
IMAGE_OCR_MAX_TEXT_CHARS = 64_000
IMAGE_OCR_MODEL_TEXT_CHUNK_CHARS = 2_000
IMAGE_OCR_MODEL_MAX_TEXT_CHUNKS = 32
IMAGE_OCR_MAX_LINES = 100
IMAGE_OCR_MAX_WORDS = 2_000
IMAGE_OCR_MAX_WORDS_PER_LINE = 100
IMAGE_OCR_MAX_LINE_TEXT_CHARS = 2_000
IMAGE_OCR_MAX_WORD_TEXT_CHARS = 512
IMAGE_OCR_MAX_AVAILABLE_LANGUAGES = 32
IMAGE_OCR_MAX_IOC_CANDIDATES = 100


IMAGE_OCR_POWERSHELL_SCRIPT = r"""param(
  [Parameter(Mandatory = $true)]
  [ValidateNotNullOrEmpty()]
  [string]$TargetPath
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding

$MaximumPixels = [uint64]40000000
$MaximumTextCharacters = 64000
$MaximumLines = 100
$MaximumWords = 2000
$MaximumWordsPerLine = 100
$MaximumLineTextCharacters = 2000
$MaximumWordTextCharacters = 512
$MaximumLanguages = 32

function Limit-Text {
  param([object]$Value, [int]$MaximumLength)
  if ($null -eq $Value) { return '' }
  $Text = [string]$Value
  if ($Text.Length -le $MaximumLength) { return $Text }
  $Length = $MaximumLength
  if (
    $Length -gt 0 -and
    [char]::IsHighSurrogate($Text[$Length - 1]) -and
    $Length -lt $Text.Length -and
    [char]::IsLowSurrogate($Text[$Length])
  ) {
    $Length -= 1
  }
  return $Text.Substring(0, $Length)
}

function New-Truncation {
  param(
    [bool]$TextTruncated,
    [bool]$LinesTruncated,
    [bool]$WordsTruncated
  )
  return [ordered]@{
    text = $TextTruncated
    lines = $LinesTruncated
    words = $WordsTruncated
  }
}

function Write-OcrFailure {
  param(
    [string]$Status,
    [string]$ErrorCode,
    [string[]]$AvailableLanguages,
    [uint32]$MaximumDimension
  )
  [ordered]@{
    schema_version = 'traceusb.image_ocr_engine.v1'
    engine_name = 'windows_media_ocr'
    status = $Status
    error_code = $ErrorCode
    powershell_version = Limit-Text $PSVersionTable.PSVersion.ToString() 64
    observed_at = [DateTime]::UtcNow.ToString('o')
    recognizer_language = $null
    available_recognizer_languages = @($AvailableLanguages)
    max_image_dimension = $MaximumDimension
    image = $null
    text = $null
    text_angle_degrees = $null
    total_text_character_count = 0
    total_line_count = 0
    returned_line_count = 0
    total_word_count = 0
    returned_word_count = 0
    lines = @()
    truncation = New-Truncation $false $false $false
  } | ConvertTo-Json -Depth 10 -Compress
  exit 0
}

function Get-UnionRegion {
  param([object[]]$Words)
  if ($Words.Count -eq 0) { return $null }
  $MinimumX = [double]::PositiveInfinity
  $MinimumY = [double]::PositiveInfinity
  $MaximumX = [double]::NegativeInfinity
  $MaximumY = [double]::NegativeInfinity
  foreach ($Word in $Words) {
    $Rectangle = $Word.BoundingRect
    $MinimumX = [Math]::Min($MinimumX, [double]$Rectangle.X)
    $MinimumY = [Math]::Min($MinimumY, [double]$Rectangle.Y)
    $MaximumX = [Math]::Max(
      $MaximumX,
      [double]$Rectangle.X + [double]$Rectangle.Width
    )
    $MaximumY = [Math]::Max(
      $MaximumY,
      [double]$Rectangle.Y + [double]$Rectangle.Height
    )
  }
  return [ordered]@{
    x = $MinimumX
    y = $MinimumY
    width = [Math]::Max(0.0, $MaximumX - $MinimumX)
    height = [Math]::Max(0.0, $MaximumY - $MinimumY)
  }
}

if (-not [System.IO.Path]::IsPathRooted($TargetPath)) {
  throw 'TargetPath must be absolute.'
}
if (-not [System.IO.File]::Exists($TargetPath)) {
  throw 'TargetPath must identify an existing file.'
}

$AvailableLanguages = @()
$MaximumDimension = [uint32]0
try {
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] |
    Out-Null
  [Windows.Storage.Streams.IRandomAccessStreamWithContentType, Windows.Storage.Streams, ContentType=WindowsRuntime] |
    Out-Null
  [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] |
    Out-Null
  [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime] |
    Out-Null
  [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] |
    Out-Null
  [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime] |
    Out-Null

  $AvailableLanguages = @(
    [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages |
      ForEach-Object { Limit-Text $_.LanguageTag 64 } |
      Where-Object { $_ } |
      Sort-Object -Unique |
      Select-Object -First $MaximumLanguages
  )
  $MaximumDimension = [uint32](
    [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
  )
  $Engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
} catch {
  Write-OcrFailure `
    'engine_unavailable' `
    'image_ocr_engine_unavailable' `
    @() `
    ([uint32]0)
}

if ($null -eq $Engine) {
  Write-OcrFailure `
    'language_unavailable' `
    'image_ocr_language_unavailable' `
    $AvailableLanguages `
    $MaximumDimension
}

$AsTask = [System.WindowsRuntimeSystemExtensions].GetMethods() |
  Where-Object {
    $_.Name -eq 'AsTask' -and
    $_.IsGenericMethod -and
    $_.GetParameters().Count -eq 1
  } |
  Select-Object -First 1
if ($null -eq $AsTask) {
  Write-OcrFailure `
    'engine_unavailable' `
    'image_ocr_engine_unavailable' `
    $AvailableLanguages `
    $MaximumDimension
}

function Await-Result {
  param([object]$Operation, [type]$ResultType)
  $Task = $AsTask.MakeGenericMethod($ResultType).Invoke(
    $null,
    @($Operation)
  )
  $Task.Wait()
  return $Task.Result
}

$Stream = $null
$Bitmap = $null
try {
  try {
    $File = Await-Result (
      [Windows.Storage.StorageFile]::GetFileFromPathAsync($TargetPath)
    ) ([Windows.Storage.StorageFile])
    $Stream = Await-Result (
      $File.OpenReadAsync()
    ) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
    $Decoder = Await-Result (
      [Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($Stream)
    ) ([Windows.Graphics.Imaging.BitmapDecoder])

    $Format = ''
    $CodecId = $Decoder.DecoderInformation.CodecId
    if (
      $CodecId -eq [Windows.Graphics.Imaging.BitmapDecoder]::PngDecoderId
    ) {
      $Format = 'png'
    } elseif (
      $CodecId -eq [Windows.Graphics.Imaging.BitmapDecoder]::JpegDecoderId
    ) {
      $Format = 'jpeg'
    } else {
      Write-OcrFailure `
        'decode_failed' `
        'image_ocr_format_unsupported' `
        $AvailableLanguages `
        $MaximumDimension
    }

    $Width = [uint32]$Decoder.PixelWidth
    $Height = [uint32]$Decoder.PixelHeight
    $PixelCount = [uint64]$Width * [uint64]$Height
    if (
      $Width -eq 0 -or
      $Height -eq 0 -or
      $Width -gt $MaximumDimension -or
      $Height -gt $MaximumDimension -or
      $PixelCount -gt $MaximumPixels
    ) {
      Write-OcrFailure `
        'resource_limit' `
        'image_ocr_resource_limit' `
        $AvailableLanguages `
        $MaximumDimension
    }

    $Bitmap = Await-Result (
      $Decoder.GetSoftwareBitmapAsync()
    ) ([Windows.Graphics.Imaging.SoftwareBitmap])
  } catch {
    Write-OcrFailure `
      'decode_failed' `
      'image_ocr_decode_failed' `
      $AvailableLanguages `
      $MaximumDimension
  }

  try {
    $Result = Await-Result (
      $Engine.RecognizeAsync($Bitmap)
    ) ([Windows.Media.Ocr.OcrResult])
  } catch {
    Write-OcrFailure `
      'recognize_failed' `
      'image_ocr_recognize_failed' `
      $AvailableLanguages `
      $MaximumDimension
  }

  $RawText = [string]$Result.Text
  $ReturnedText = Limit-Text $RawText $MaximumTextCharacters
  $AllLines = @($Result.Lines | ForEach-Object { $_ })
  $TotalLineCount = $AllLines.Count
  $TotalWordCount = 0
  foreach ($Line in $AllLines) {
    $TotalWordCount += @(
      $Line.Words | ForEach-Object { $_ }
    ).Count
  }

  $ProjectedLines = New-Object 'System.Collections.Generic.List[object]'
  $ReturnedWordCount = 0
  $ReturnedLineCount = [Math]::Min(
    $TotalLineCount,
    $MaximumLines
  )
  for ($LineIndex = 0; $LineIndex -lt $ReturnedLineCount; $LineIndex++) {
    $Line = $AllLines[$LineIndex]
    $AllWords = @($Line.Words | ForEach-Object { $_ })
    $ProjectedWords = New-Object 'System.Collections.Generic.List[object]'
    $RemainingWords = [Math]::Max(
      0,
      $MaximumWords - $ReturnedWordCount
    )
    $LineWordLimit = [Math]::Min(
      $MaximumWordsPerLine,
      $RemainingWords
    )
    $ReturnedLineWords = [Math]::Min(
      $AllWords.Count,
      $LineWordLimit
    )
    for (
      $WordIndex = 0;
      $WordIndex -lt $ReturnedLineWords;
      $WordIndex++
    ) {
      $Word = $AllWords[$WordIndex]
      $Rectangle = $Word.BoundingRect
      $ProjectedWords.Add([pscustomobject][ordered]@{
        word_index = $WordIndex
        text = Limit-Text $Word.Text $MaximumWordTextCharacters
        region = [ordered]@{
          x = [double]$Rectangle.X
          y = [double]$Rectangle.Y
          width = [double]$Rectangle.Width
          height = [double]$Rectangle.Height
        }
      })
      $ReturnedWordCount += 1
    }

    $LineText = [string]$Line.Text
    $ProjectedLines.Add([pscustomobject][ordered]@{
      line_index = $LineIndex
      text = Limit-Text $LineText $MaximumLineTextCharacters
      text_truncated = (
        $LineText.Length -gt $MaximumLineTextCharacters
      )
      region = Get-UnionRegion $AllWords
      words = @($ProjectedWords | ForEach-Object { $_ })
    })
  }

  $TextAngle = $null
  if ($null -ne $Result.TextAngle) {
    $TextAngle = [double]$Result.TextAngle
  }
  [ordered]@{
    schema_version = 'traceusb.image_ocr_engine.v1'
    engine_name = 'windows_media_ocr'
    status = 'completed'
    error_code = $null
    powershell_version = Limit-Text $PSVersionTable.PSVersion.ToString() 64
    observed_at = [DateTime]::UtcNow.ToString('o')
    recognizer_language = Limit-Text (
      $Engine.RecognizerLanguage.LanguageTag
    ) 64
    available_recognizer_languages = @($AvailableLanguages)
    max_image_dimension = $MaximumDimension
    image = [ordered]@{
      format = $Format
      width = $Width
      height = $Height
      pixel_count = $PixelCount
    }
    text = $ReturnedText
    text_angle_degrees = $TextAngle
    total_text_character_count = $RawText.Length
    total_line_count = $TotalLineCount
    returned_line_count = $ReturnedLineCount
    total_word_count = $TotalWordCount
    returned_word_count = $ReturnedWordCount
    lines = @($ProjectedLines | ForEach-Object { $_ })
    truncation = New-Truncation `
      ($RawText.Length -gt $ReturnedText.Length) `
      ($TotalLineCount -gt $ReturnedLineCount) `
      ($TotalWordCount -gt $ReturnedWordCount)
  } | ConvertTo-Json -Depth 10 -Compress
} finally {
  if ($null -ne $Bitmap) {
    $Bitmap.Dispose()
  }
  if ($null -ne $Stream) {
    $Stream.Dispose()
  }
}
"""


# Updated together with IMAGE_OCR_POWERSHELL_SCRIPT. A literal digest makes
# profile drift visible in source review and package tests.
IMAGE_OCR_SCRIPT_SHA256 = (
    "6d6ee91394e2c908c355c9bf44ad4ab269fd8aac8450f761c37e3b21b91f4bd3"
)


__all__ = [
    "IMAGE_OCR_ANALYSIS_SCHEMA",
    "IMAGE_OCR_ENGINE_SCHEMA",
    "IMAGE_OCR_MAX_AVAILABLE_LANGUAGES",
    "IMAGE_OCR_MAX_IMAGE_BYTES",
    "IMAGE_OCR_MAX_IMAGE_DIMENSION",
    "IMAGE_OCR_MAX_IOC_CANDIDATES",
    "IMAGE_OCR_MAX_LINES",
    "IMAGE_OCR_MAX_LINE_TEXT_CHARS",
    "IMAGE_OCR_MAX_OUTPUT_BYTES",
    "IMAGE_OCR_MAX_PIXELS",
    "IMAGE_OCR_MAX_TEXT_CHARS",
    "IMAGE_OCR_MAX_WORDS",
    "IMAGE_OCR_MAX_WORDS_PER_LINE",
    "IMAGE_OCR_MAX_WORD_TEXT_CHARS",
    "IMAGE_OCR_MODEL_MAX_TEXT_CHUNKS",
    "IMAGE_OCR_MODEL_TEXT_CHUNK_CHARS",
    "IMAGE_OCR_POWERSHELL_SCRIPT",
    "IMAGE_OCR_SCRIPT_SHA256",
    "IMAGE_OCR_TIMEOUT_SECONDS",
    "IMAGE_OCR_TOOL_NAME",
]
