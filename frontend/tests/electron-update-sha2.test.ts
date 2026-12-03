import { createHash } from "node:crypto";
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { createRequire } from "node:module";
import { describe, expect, it } from "vitest";

type BuilderUpdateInfo = {
  files: Array<{ url: string; sha2?: string; sha512?: string }>;
  sha2?: string;
  sha512?: string;
};

type UpdateInfoTask = { info: BuilderUpdateInfo };

type UpdateInfoBuilder = {
  createUpdateInfoTasks(
    event: unknown,
    publishConfigs: unknown[],
  ): Promise<UpdateInfoTask[]>;
};

type CachedFileInfo = { info: { sha2?: string; sha512?: string } };

type CacheLogger = {
  info: (message: string) => void;
  warn: (message: string) => void;
};

type DownloadedUpdateHelper = {
  setDownloadedFile(
    downloadedFile: string,
    packageFile: null,
    versionInfo: unknown,
    fileInfo: CachedFileInfo,
    updateFileName: string,
    isSaveCache: boolean,
  ): Promise<void>;
  getValidCachedUpdateFile(
    fileInfo: CachedFileInfo,
    logger: CacheLogger,
  ): Promise<string | null>;
};

const require = createRequire(import.meta.url);

function loadPackageModule<T>(packageName: string, relativeFile: string): T {
  const packageEntry = require.resolve(packageName);
  return require(join(dirname(packageEntry), relativeFile)) as T;
}

describe("Electron updater SHA-256 metadata", () => {
  it("electron-builder writes GitHub-compatible SHA-256 hex into update metadata", async () => {
    const builder = loadPackageModule<UpdateInfoBuilder>(
      "app-builder-lib",
      "publish/updateInfoBuilder.js",
    );
    const { Platform } = loadPackageModule<{
      Platform: { WINDOWS: unknown };
    }>("app-builder-lib", "core.js");
    const cacheDir = mkdtempSync(join(tmpdir(), "vectora-builder-sha2-"));
    const artifact = join(cacheDir, "Vectora-0.1.27-win-x64.exe");
    const contents = "release artifact";
    writeFileSync(artifact, contents);

    const packager = {
      platform: Platform.WINDOWS,
      platformSpecificBuildOptions: {
        releaseInfo: { releaseNotes: "Release notes" },
      },
      config: { generateUpdatesFilesForAllChannels: false },
      appInfo: { version: "0.1.27" },
      metadata: { dependencies: { "electron-updater": "6.8.11" } },
    };
    const tasks = await builder.createUpdateInfoTasks(
      {
        packager,
        file: artifact,
        arch: null,
        target: { outDir: cacheDir },
      },
      [{ provider: "generic", url: "https://updates.example.test" }],
    );

    const expected = createHash("sha256").update(contents).digest("hex");
    expect(tasks).toHaveLength(1);
    expect(tasks[0]?.info.files[0]).toEqual({
      url: "Vectora-0.1.27-win-x64.exe",
      sha2: expected,
    });
    expect(tasks[0]?.info.sha2).toBe(expected);
    expect(tasks[0]?.info.sha512).toBeUndefined();
  });

  it("persists and accepts a cached update when its SHA-256 digest matches", async () => {
    const updater = loadPackageModule<{
      DownloadedUpdateHelper: new (cacheDir: string) => DownloadedUpdateHelper;
    }>("electron-updater", "DownloadedUpdateHelper.js");
    const cacheDir = mkdtempSync(join(tmpdir(), "vectora-updater-sha2-"));
    const pendingDir = join(cacheDir, "pending");
    const fileName = "Vectora-0.1.27.AppImage";
    const contents = "cached release artifact";
    const digest = createHash("sha256").update(contents).digest("hex");
    mkdirSync(pendingDir, { recursive: true });
    writeFileSync(join(pendingDir, fileName), contents);
    const helper = new updater.DownloadedUpdateHelper(cacheDir);
    await helper.setDownloadedFile(
      join(pendingDir, fileName),
      null,
      { version: "0.1.27" },
      { info: { sha2: digest } },
      fileName,
      true,
    );
    expect(
      JSON.parse(readFileSync(join(pendingDir, "update-info.json"), "utf8")),
    ).toMatchObject({ fileName, sha2: digest });
    const logger: CacheLogger = {
      info: () => undefined,
      warn: () => undefined,
    };

    await expect(
      helper.getValidCachedUpdateFile({ info: { sha2: digest } }, logger),
    ).resolves.toBe(join(pendingDir, fileName));
  });

  it("rejects a cached update whose bytes do not match the GitHub digest", async () => {
    const updater = loadPackageModule<{
      DownloadedUpdateHelper: new (cacheDir: string) => DownloadedUpdateHelper;
    }>("electron-updater", "DownloadedUpdateHelper.js");
    const cacheDir = mkdtempSync(
      join(tmpdir(), "vectora-updater-sha2-invalid-"),
    );
    const pendingDir = join(cacheDir, "pending");
    const fileName = "Vectora-0.1.27.AppImage";
    const digest = createHash("sha256").update("expected bytes").digest("hex");
    mkdirSync(pendingDir, { recursive: true });
    writeFileSync(join(pendingDir, fileName), "tampered bytes");
    writeFileSync(
      join(pendingDir, "update-info.json"),
      JSON.stringify({ fileName, sha2: digest, isAdminRightsRequired: false }),
    );
    const helper = new updater.DownloadedUpdateHelper(cacheDir);
    const logger: CacheLogger = {
      info: () => undefined,
      warn: () => undefined,
    };

    await expect(
      helper.getValidCachedUpdateFile({ info: { sha2: digest } }, logger),
    ).resolves.toBeNull();
  });
});
