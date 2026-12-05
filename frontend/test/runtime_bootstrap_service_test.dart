import 'dart:io';

import 'package:autolabel/core/project_paths.dart';
import 'package:autolabel/models/runtime_manifest.dart';
import 'package:autolabel/services/runtime_bootstrap_service.dart';
import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;

void main() {
  late Directory temp;
  late RuntimeBootstrapService service;

  setUp(() {
    temp = Directory.systemTemp.createTempSync('autolabel-runtime-test-');
    service = RuntimeBootstrapService();
  });

  tearDown(() {
    temp.deleteSync(recursive: true);
  });

  test('rejects an installed folder that traverses outside runtime root',
      () async {
    final executableHash = sha256.convert([1]).toString();
    final package = _package(
      folder: '..${p.separator}escape',
      executableSha256: executableHash,
    );

    await expectLater(
      service.requireValidInstalledRuntime(
        RuntimeManifest(version: '1', runtimes: {'cpu': package}),
        installed: _installed(
          folder: package.folder,
          executableSha256: executableHash,
        ),
        runtimeRoot: temp.path,
      ),
      throwsA(isA<StateError>()),
    );
  });

  test('rejects a backend executable hash mismatch', () async {
    final executable = _writeExecutable(temp, [1, 2, 3]);
    final expectedHash = sha256.convert([4, 5, 6]).toString();
    final package = _package(executableSha256: expectedHash);

    expect(executable.existsSync(), isTrue);
    await expectLater(
      service.requireValidInstalledRuntime(
        RuntimeManifest(version: '1', runtimes: {'cpu': package}),
        installed: _installed(executableSha256: expectedHash),
        runtimeRoot: temp.path,
      ),
      throwsA(
        isA<StateError>().having(
          (error) => error.message,
          'message',
          contains('checksum mismatch'),
        ),
      ),
    );
  });

  test('pinned installer variant selects that runtime', () async {
    final manifest = RuntimeManifest(
      version: '1',
      runtimes: {
        'cpu': _package(executableSha256: packageHash),
        'cuda-cu126': _package(
          id: 'cuda-cu126',
          folder: 'cuda',
          label: 'NVIDIA GPU (CUDA 12.6)',
          executableSha256: packageHash,
        ),
      },
    );

    final cpu = await service.selectRuntimePackage(
      manifest,
      pinnedVariantId: 'cpu',
    );
    final cuda = await service.selectRuntimePackage(
      manifest,
      pinnedVariantId: 'cuda-cu126',
    );

    expect(cpu.id, 'cpu');
    expect(cpu.folder, 'cpu');
    expect(cuda.id, 'cuda-cu126');
    expect(cuda.folder, 'cuda');
  });

  test('rejects a pinned runtime that is not in the manifest', () async {
    final manifest = RuntimeManifest(
      version: '1',
      runtimes: {
        'cpu': _package(executableSha256: packageHash),
        'cuda-cu126': _package(
          id: 'cuda-cu126',
          folder: 'cuda',
          executableSha256: packageHash,
        ),
      },
    );

    await expectLater(
      service.selectRuntimePackage(manifest, pinnedVariantId: 'other'),
      throwsA(
        isA<StateError>().having(
          (error) => error.message,
          'message',
          contains('not in the manifest'),
        ),
      ),
    );
  });

  test('accepts a contained runtime with matching immutable metadata',
      () async {
    final executable = _writeExecutable(temp, [1, 2, 3]);
    final executableHash = sha256.convert([1, 2, 3]).toString();
    final package = _package(executableSha256: executableHash);

    final resolved = await service.requireValidInstalledRuntime(
      RuntimeManifest(version: '1', runtimes: {'cpu': package}),
      installed: _installed(executableSha256: executableHash),
      runtimeRoot: temp.path,
    );

    expect(resolved, await executable.resolveSymbolicLinks());
  });
}

const packageHash =
    'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';

RuntimePackageInfo _package({
  String id = 'cpu',
  String folder = 'cpu',
  String label = 'CPU',
  required String executableSha256,
}) {
  return RuntimePackageInfo(
    id: id,
    folder: folder,
    label: label,
    minDriverVersion: 0,
    filename: 'runtime.zip',
    url: 'https://example.invalid/runtime.zip',
    sha256: packageHash,
    executableSha256: executableSha256,
    sizeBytes: 1,
  );
}

InstalledRuntimeInfo _installed({
  String folder = 'cpu',
  required String executableSha256,
}) {
  return InstalledRuntimeInfo(
    variantId: 'cpu',
    folder: folder,
    version: '1',
    sha256: packageHash,
    executableSha256: executableSha256,
    device: 'cpu',
  );
}

File _writeExecutable(Directory root, List<int> bytes) {
  final executableName = Platform.isWindows
      ? '${ProjectPaths.bundledBackendExeName}.exe'
      : ProjectPaths.bundledBackendExeName;
  final executable = File(
    p.join(
      root.path,
      'cpu',
      ProjectPaths.bundledBackendDirName,
      executableName,
    ),
  );
  executable.parent.createSync(recursive: true);
  executable.writeAsBytesSync(bytes);
  return executable;
}
