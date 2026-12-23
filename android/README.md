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

A new `.cpp` file in `gframe/` must also be added to the list in `edopro-android.patch` (`jni/Android.mk`),
otherwise linking fails.

## Signing key

Android installs an update only if it has the same key as the installed app. The key is **not** in this repository
and must never be: `.gitignore` leaves out `*.jks` and `*.keystore`.

- On a computer: `ANDROID_KEYSTORE` (path of the file) and `ANDROID_KEYSTORE_PASSWORD`.
- In Actions: the repository secrets `ANDROID_KEYSTORE_BASE64` (the file, from `base64 -w0`) and `ANDROID_KEYSTORE_PASSWORD`.
  They are used only when the workflow is started by hand. Without them the APK has a throwaway key and is only for tests.
