import 'dart:convert';
import 'dart:io';

class FolderPickerService {
  const FolderPickerService();

  Future<String?> pickDirectory({String description = 'Select folder'}) async {
    if (!Platform.isWindows) {
      return null;
    }

    final escaped = description.replaceAll("'", "''");
    final script = '''
Add-Type -TypeDefinition @'
$_modernFolderPickerSource
'@
\$path = [AutolabelFolderPicker]::Pick('$escaped')
if (\$path) {
  Write-Output \$path
}
''';

    return _runPickerScript(script);
  }

  // WinForms FolderBrowserDialog on Windows PowerShell is the legacy tree
  // picker; IFileOpenDialog with FOS_PICKFOLDERS is the Explorer-style one
  // (search box, address bar, Quick Access).
  static const _modernFolderPickerSource = r'''
using System;
using System.Runtime.InteropServices;

public static class AutolabelFolderPicker {
  [ComImport, Guid("DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7")]
  private class FileOpenDialogCoClass {}

  [ComImport, Guid("42f85136-db7e-439c-85f1-e4075d135fc8"),
   InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  private interface IFileDialog {
    [PreserveSig] int Show(IntPtr parent);
    void SetFileTypes(uint count, IntPtr filterSpec);
    void SetFileTypeIndex(uint index);
    void GetFileTypeIndex(out uint index);
    void Advise(IntPtr events, out uint cookie);
    void Unadvise(uint cookie);
    void SetOptions(uint options);
    void GetOptions(out uint options);
    void SetDefaultFolder(IShellItem item);
    void SetFolder(IShellItem item);
    void GetFolder(out IShellItem item);
    void GetCurrentSelection(out IShellItem item);
    void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string name);
    void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string name);
    void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string title);
    void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
    void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
    void GetResult(out IShellItem item);
  }

  [ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"),
   InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  private interface IShellItem {
    void BindToHandler(IntPtr bindCtx, ref Guid handler, ref Guid iid, out IntPtr result);
    void GetParent(out IShellItem parent);
    void GetDisplayName(uint sigdn, [MarshalAs(UnmanagedType.LPWStr)] out string name);
  }

  [DllImport("user32.dll")]
  private static extern IntPtr GetForegroundWindow();

  private const uint FOS_PICKFOLDERS = 0x20;
  private const uint FOS_FORCEFILESYSTEM = 0x40;
  private const uint FOS_PATHMUSTEXIST = 0x800;
  private const uint SIGDN_FILESYSPATH = 0x80058000;

  public static string Pick(string title) {
    var dialog = (IFileDialog)new FileOpenDialogCoClass();
    uint options;
    dialog.GetOptions(out options);
    dialog.SetOptions(options | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST);
    dialog.SetTitle(title);
    if (dialog.Show(GetForegroundWindow()) != 0) {
      return null;
    }
    IShellItem item;
    dialog.GetResult(out item);
    string path;
    item.GetDisplayName(SIGDN_FILESYSPATH, out path);
    return path;
  }
}
''';

  Future<String?> pickImageFile(
      {String description = 'Select cover image'}) async {
    if (!Platform.isWindows) {
      return null;
    }

    final escaped = description.replaceAll("'", "''");
    final script = '''
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()
\$d = New-Object System.Windows.Forms.OpenFileDialog
\$d.Title = '$escaped'
\$d.Filter = 'Images (*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.gif)|*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.gif|All files (*.*)|*.*'
\$d.CheckFileExists = \$true
\$d.Multiselect = \$false
\$result = \$d.ShowDialog()
if (\$result -eq [System.Windows.Forms.DialogResult]::OK) {
  Write-Output \$d.FileName
}
''';

    return _runPickerScript(script);
  }

  Future<String?> _runPickerScript(String script) async {
    final result = await Process.run(
      'powershell',
      [
        '-NoProfile',
        '-STA',
        '-Command',
        '[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n$script',
      ],
      runInShell: false,
      stdoutEncoding: utf8,
    );

    if (result.exitCode != 0) {
      return null;
    }

    final path = '${result.stdout}'.trim();
    if (path.isEmpty) {
      return null;
    }
    return path.replaceAll('\r', '');
  }
}
