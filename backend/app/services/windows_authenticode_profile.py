from __future__ import annotations


WINDOWS_AUTHENTICODE_TOOL_NAME = "windows_authenticode_analyze"
WINDOWS_AUTHENTICODE_ENGINE_SCHEMA = (
    "traceusb.windows_authenticode_engine.v1"
)
WINDOWS_AUTHENTICODE_ANALYSIS_SCHEMA = (
    "traceusb.windows_authenticode_analysis.v1"
)
WINDOWS_AUTHENTICODE_TIMEOUT_SECONDS = 30
WINDOWS_AUTHENTICODE_MAX_OUTPUT_BYTES = 256 * 1024


WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT = r"""param(
  [Parameter(Mandatory = $true)]
  [ValidateNotNullOrEmpty()]
  [string]$TargetPath
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding

function Limit-Text {
  param([object]$Value, [int]$MaximumLength)
  if ($null -eq $Value) { return '' }
  $Text = [string]$Value
  if ($Text.Length -le $MaximumLength) { return $Text }
  return $Text.Substring(0, $MaximumLength)
}

$WinTrustSource = @"
using System;
using System.Runtime.InteropServices;

public static class TraceUsbOfflineWinTrust
{
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct WINTRUST_FILE_INFO
    {
        public UInt32 cbStruct;
        [MarshalAs(UnmanagedType.LPWStr)]
        public string pcwszFilePath;
        public IntPtr hFile;
        public IntPtr pgKnownSubject;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct WINTRUST_DATA
    {
        public UInt32 cbStruct;
        public IntPtr pPolicyCallbackData;
        public IntPtr pSIPClientData;
        public UInt32 dwUIChoice;
        public UInt32 fdwRevocationChecks;
        public UInt32 dwUnionChoice;
        public IntPtr pFile;
        public UInt32 dwStateAction;
        public IntPtr hWVTStateData;
        public IntPtr pwszURLReference;
        public UInt32 dwProvFlags;
        public UInt32 dwUIContext;
        public IntPtr pSignatureSettings;
    }

    [DllImport(
        "wintrust.dll",
        ExactSpelling = true,
        CharSet = CharSet.Unicode,
        SetLastError = false
    )]
    private static extern Int32 WinVerifyTrust(
        IntPtr hwnd,
        [MarshalAs(UnmanagedType.LPStruct)] Guid pgActionID,
        ref WINTRUST_DATA pWVTData
    );

    public static UInt32 VerifyEmbeddedSignatureOffline(string path)
    {
        WINTRUST_FILE_INFO fileInfo = new WINTRUST_FILE_INFO();
        fileInfo.cbStruct = (UInt32)Marshal.SizeOf(
            typeof(WINTRUST_FILE_INFO)
        );
        fileInfo.pcwszFilePath = path;
        fileInfo.hFile = IntPtr.Zero;
        fileInfo.pgKnownSubject = IntPtr.Zero;

        IntPtr fileInfoPointer = Marshal.AllocHGlobal(
            Marshal.SizeOf(typeof(WINTRUST_FILE_INFO))
        );
        Marshal.StructureToPtr(fileInfo, fileInfoPointer, false);

        WINTRUST_DATA data = new WINTRUST_DATA();
        data.cbStruct = (UInt32)Marshal.SizeOf(typeof(WINTRUST_DATA));
        data.pPolicyCallbackData = IntPtr.Zero;
        data.pSIPClientData = IntPtr.Zero;
        data.dwUIChoice = 2;              // WTD_UI_NONE
        data.fdwRevocationChecks = 0;     // WTD_REVOKE_NONE
        data.dwUnionChoice = 1;           // WTD_CHOICE_FILE
        data.pFile = fileInfoPointer;
        data.dwStateAction = 1;           // WTD_STATEACTION_VERIFY
        data.hWVTStateData = IntPtr.Zero;
        data.pwszURLReference = IntPtr.Zero;
        data.dwProvFlags =
            0x00000010 |                  // WTD_REVOCATION_CHECK_NONE
            0x00001000;                   // WTD_CACHE_ONLY_URL_RETRIEVAL
        data.dwUIContext = 0;
        data.pSignatureSettings = IntPtr.Zero;

        Guid action = new Guid(
            "00AAC56B-CD44-11d0-8CC2-00C04FC295EE"
        ); // WINTRUST_ACTION_GENERIC_VERIFY_V2
        Int32 result;
        try
        {
            result = WinVerifyTrust(IntPtr.Zero, action, ref data);
        }
        finally
        {
            data.dwStateAction = 2;       // WTD_STATEACTION_CLOSE
            WinVerifyTrust(IntPtr.Zero, action, ref data);
            Marshal.DestroyStructure(
                fileInfoPointer,
                typeof(WINTRUST_FILE_INFO)
            );
            Marshal.FreeHGlobal(fileInfoPointer);
        }
        return unchecked((UInt32)result);
    }
}
"@

if (-not [System.IO.Path]::IsPathRooted($TargetPath)) {
  throw 'TargetPath must be absolute.'
}
if (-not [System.IO.File]::Exists($TargetPath)) {
  throw 'TargetPath must identify an existing file.'
}

Add-Type -TypeDefinition $WinTrustSource -Language CSharp
$TrustCode = [TraceUsbOfflineWinTrust]::VerifyEmbeddedSignatureOffline(
  $TargetPath
)

$Certificate = $null
try {
  $LegacyCertificate =
    [System.Security.Cryptography.X509Certificates.X509Certificate]::
      CreateFromSignedFile($TargetPath)
  $Certificate = New-Object `
    System.Security.Cryptography.X509Certificates.X509Certificate2(
      $LegacyCertificate
    )
} catch [System.Security.Cryptography.CryptographicException] {
  $Certificate = $null
}

$CertificateProjection = $null
if ($null -ne $Certificate) {
  try {
    $EnhancedKeyUsages = New-Object 'System.Collections.Generic.List[object]'
    foreach ($Extension in $Certificate.Extensions) {
      if (
        $Extension -is
        [System.Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]
      ) {
        foreach ($Usage in $Extension.EnhancedKeyUsages) {
          $EnhancedKeyUsages.Add([pscustomobject][ordered]@{
            oid = Limit-Text $Usage.Value 128
            name = Limit-Text $Usage.FriendlyName 512
          })
        }
      }
    }
    $EnhancedKeyUsages = @(
      $EnhancedKeyUsages |
        Sort-Object oid, name -Unique |
        Select-Object -First 32
    )
    $Sha256 = [System.Security.Cryptography.SHA256]::Create()
    try {
      $CertificateSha256 = (
        [System.BitConverter]::ToString(
          $Sha256.ComputeHash($Certificate.RawData)
        ).Replace('-', '').ToLowerInvariant()
      )
    } finally {
      $Sha256.Dispose()
    }
    $CertificateProjection = [ordered]@{
      subject = Limit-Text $Certificate.Subject 2048
      issuer = Limit-Text $Certificate.Issuer 2048
      thumbprint_sha1 = (
        (Limit-Text $Certificate.Thumbprint 128).ToLowerInvariant()
      )
      certificate_sha256 = Limit-Text $CertificateSha256 128
      serial_number = (
        (Limit-Text $Certificate.SerialNumber 512).ToLowerInvariant()
      )
      not_before_utc = $Certificate.NotBefore.ToUniversalTime().ToString('o')
      not_after_utc = $Certificate.NotAfter.ToUniversalTime().ToString('o')
      signature_algorithm_oid = Limit-Text (
        $Certificate.SignatureAlgorithm.Value
      ) 128
      public_key_algorithm_oid = Limit-Text (
        $Certificate.PublicKey.Oid.Value
      ) 128
      enhanced_key_usages = $EnhancedKeyUsages
    }
  } finally {
    $Certificate.Dispose()
  }
}

[ordered]@{
  schema_version = 'traceusb.windows_authenticode_engine.v1'
  engine_name = 'winverifytrust_embedded_offline'
  powershell_version = Limit-Text $PSVersionTable.PSVersion.ToString() 64
  observed_at = [DateTime]::UtcNow.ToString('o')
  hresult = ('0x{0:x8}' -f [uint32]$TrustCode)
  certificate_present = ($null -ne $CertificateProjection)
  certificate = $CertificateProjection
} | ConvertTo-Json -Depth 7 -Compress
"""


# Updated together with WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT. A literal digest
# makes profile drift visible in source review and package tests.
WINDOWS_AUTHENTICODE_SCRIPT_SHA256 = (
    "ec6ac162a1b786b18b3fc45d01f4f1b1962cfcea6b329157f8459bfa174d5cdf"
)


__all__ = [
    "WINDOWS_AUTHENTICODE_ANALYSIS_SCHEMA",
    "WINDOWS_AUTHENTICODE_ENGINE_SCHEMA",
    "WINDOWS_AUTHENTICODE_MAX_OUTPUT_BYTES",
    "WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT",
    "WINDOWS_AUTHENTICODE_SCRIPT_SHA256",
    "WINDOWS_AUTHENTICODE_TIMEOUT_SECONDS",
    "WINDOWS_AUTHENTICODE_TOOL_NAME",
]
