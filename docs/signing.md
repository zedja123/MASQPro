# Signing the Windows files with SignPath

`MASQPro.exe` and `MASQProSetup.exe` can be signed by [SignPath](https://signpath.io) in GitHub Actions. This is off until
the repository variable `SIGNPATH_ORGANIZATION_ID` exists. Without it the workflows make unsigned files, as before.

## What happens in a release

1. "Windows test client" with `release` compiles `MASQPro.exe`, sends it to SignPath, waits, and puts the signed file in `MASQPro.zip`.
2. "Installers" with `windows_run` makes `MASQProSetup.exe` around that program and has it signed too.

Each of the two waits up to 2 hours for the approval in SignPath. A refused or late request, or a file without a correct signature, stops the run.
Sign before the update list is made: signing changes the MD5 and SHA-256.
Not signed: `ocgcore.dll` (the program does not use it), WindBot, the uninstaller, and the files of the other systems.

## Set up

1. In SignPath: a project with the slug `MASQPro` and this repository; the trusted build system "GitHub.com", linked to the project.
2. Two artifact configurations, `program` and `installer`, with the text of `installer/signpath/program.xml` and `installer/signpath/installer.xml`.
3. The signing policies `test-signing` and `release-signing`, and a user with only the right to submit, with an API token.
4. In GitHub, Settings > Secrets and variables > Actions: the secret `SIGNPATH_API_TOKEN`, the variable `SIGNPATH_POLICY` with
   `test-signing`, and the variable `SIGNPATH_ORGANIZATION_ID`.
5. Make a release build with `test-signing`. Never publish it: Windows does not trust that certificate. Then delete `SIGNPATH_POLICY`, and `release-signing` is used.

## The free certificate of SignPath Foundation

Its [conditions](https://signpath.org/terms) (read on 2026-12-29) that MASQPro does not meet, or may not:

- A modified version of another project may be signed only if that project publishes signed builds. EDOPro 41.0.2 for Windows is not signed.
- No component that is not open source. The installer has pictures and sounds taken from the first installer (`installer/Output`), whose licences are not recorded.
- A verifiable reputation of the project, which SignPath judges.
- A privacy policy, shown during installation, with a way to turn off what sends data that the player did not ask for.
- Multi-factor sign-in for everyone in the team, for GitHub and SignPath.
- A section "Code signing policy" on the home page and the download page. Add it only after SignPath accepts the project:

> Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org).
> Committers, reviewers and approvers: [zedja123](https://github.com/zedja123). Privacy policy: (link).

With this certificate, Windows shows "SignPath Foundation" as the publisher.
