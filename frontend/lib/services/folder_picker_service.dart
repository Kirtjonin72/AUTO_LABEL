import 'dart:io';

class FolderPickerService {
  const FolderPickerService();

  Future<String?> pickDirectory({String description = 'Select folder'}) async {
    if (!Platform.isWindows) {
      return null;
    }

    final escaped = description.replaceAll("'", "''");
    final script = '''
Add-Type -AssemblyName System.Windows.Forms
\$d = New-Object System.Windows.Forms.FolderBrowserDialog
\$d.Description = '$escaped'
\$d.ShowNewFolderButton = \$true
if (\$d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
  Write-Output \$d.SelectedPath
}
''';

    return _runPickerScript(script);
  }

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
      ['-NoProfile', '-STA', '-Command', script],
      runInShell: false,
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
