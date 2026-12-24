# MASQPro for Android

`build.sh` makes the APK from this repository and from the Android project of EDOPro
([edo9300/edopro-android](https://github.com/edo9300/edopro-android)), which it downloads together with the game files.

- **Needs:** Linux, JDK 17 or newer, `lua5.3`, `7z`, Python with Pillow, and the Android SDK in `ANDROID_HOME`
  with `platforms;android-36`, `build-tools;36.0.0` and `ndk;21.4.7075529`.
- **Result:** `build/android/MASQPro.apk`, or `MASQPro-test.apk` without the key.
- **In Actions:** "Android" builds it by hand (workflow_dispatch) and for pull requests that change the code.

## Files

- `edopro-android.patch`: the changes to edopro-android (name, folder, app id `me.zedja.masqpro`, list of source files).
- `config/`: the settings of the installer for Windows, without `has_core` and `core_path`. On Android the engine is a
  separate file, and with those two the engine of EDOPro would replace the one of MASQPro.
- `icons.py`: the launcher icons, from `installer/masqpro.ico`.

## Differences from edopro-android at start-up

- `targetSdkVersion` is 28, as in the released EDOPro app, and pointer tagging is off: `libWindbot.aar` has a Mono
  from 2018, and the app closed at the start on Android 16 with target 36.
- Mono starts in `MainActivity.startWindBot`, not in a content provider before the first window. If the app closes twice
  in a row while Mono starts, the game goes on without the computer opponents until the next version.
- `CrashReport.java`: when the game closed by itself, the next start shows the reason (Android 11 and newer), to share
  or copy. Nothing is sent by itself.

## Signing in with Discord

Android pauses the game behind the browser, so the page after the sign-in has a link `masqpro://signin?id=…&code=…`.
`SignInActivity` takes it and hands it to the game, or starts the game if Android closed it meanwhile (then the player
signs in again). The game accepts only the id of its own sign-in. The code can also be typed.

A new `.cpp` file in `gframe/` must also be added to the list in `edopro-android.patch` (`jni/Android.mk`),
otherwise linking fails.

## Signing key

Android installs an update only if it has the same key as the installed app. The key is **not** in this repository
and must never be: `.gitignore` leaves out `*.jks` and `*.keystore`.

- On a computer: `ANDROID_KEYSTORE` (path of the file) and `ANDROID_KEYSTORE_PASSWORD`.
- In Actions: the repository secrets `ANDROID_KEYSTORE_BASE64` (the file, from `base64 -w0`) and `ANDROID_KEYSTORE_PASSWORD`.
  They are used only when the workflow is started by hand. Without them the APK has a throwaway key and is only for tests.
