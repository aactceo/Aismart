# Code signing policy — سياسة توقيع الشيفرة

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).

توقيع مجاني من SignPath.io، والشهادة صادرة عن مؤسسة SignPath Foundation.

## What is signed — ما الذي يُوقَّع

| File | Built from | Built by |
|---|---|---|
| `NourOS-Setup.exe` (Windows setup) | `packaging/windows/nour-setup.nsi` and `distro/preview/run-on-windows.ps1` in this repository | GitHub Actions: `.github/workflows/build-iso.yml` and `.github/workflows/publish-release.yml` |

Only files built by these workflows from this public repository are submitted for signing. No file built on a personal computer is ever signed.

لا يُوقَّع إلا ما يُبنى آلياً على GitHub Actions من هذا المستودع العام، ولا يُوقَّع أي ملف يُبنى على جهاز شخصي.

## Team and roles — الفريق والأدوار

| Role | Members |
|---|---|
| Committers and reviewers | [a.altarawneh](https://github.com/aactceo) (Ashraf Al Tarawneh — أشرف الطراونة) |
| Approvers (each release signing request) | [a.altarawneh](https://github.com/aactceo) |

Every team member uses multi-factor authentication on GitHub and on SignPath.

يستخدم كل عضو في الفريق التحقق متعدد العوامل (MFA) على GitHub وعلى SignPath.

## How a release is signed — كيف يُوقَّع الإصدار

1. A release build runs on GitHub Actions from a commit on the default branch or a `v*` tag.
2. The workflow uploads the unsigned `NourOS-Setup.exe` and submits it to SignPath.
3. An approver checks the request (source commit, workflow run) and approves it in SignPath.
4. The signed file replaces the unsigned one, its SHA-256 goes into `SHA256SUMS`, and both are published in the GitHub release.

## Privacy policy — سياسة الخصوصية

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.

When you run `NourOS-Setup.exe`, it downloads the Nour OS release files from GitHub (github.com) and, if missing, Oracle VirtualBox from its official site, because that is what you asked it to do. It sends no personal data and no usage statistics.

Inside Nour OS, the AI works on the device by default. Cloud AI (Claude) is used only after the user turns it on and adds their own key; the Nour Mail and Nour Meet features contact only the mail and meeting servers the user sets up.

لا يرسل هذا البرنامج أي معلومات إلى أنظمة أخرى على الشبكة إلا بطلب صريح من المستخدم أو من يثبّته أو يشغّله. برنامج الإعداد ينزّل ملفات نور من GitHub، و VirtualBox من موقعه الرسمي إن لم يكن مثبتاً، ولا يرسل بيانات شخصية ولا إحصاءات استخدام.

## Setup for maintainers — إعداد التوقيع للمشرفين

The signing steps in the workflows are skipped until these are set in the repository settings (Settings → Secrets and variables → Actions):

| Kind | Name | Value |
|---|---|---|
| Secret | `SIGNPATH_API_TOKEN` | API token of a SignPath CI user (submitter role) |
| Variable | `SIGNPATH_ORGANIZATION_ID` | SignPath organization ID — setting it turns signing on |
| Variable (optional) | `SIGNPATH_PROJECT_SLUG` | default `nour-os` |
| Variable (optional) | `SIGNPATH_SIGNING_POLICY` | default `release-signing` |
| Variable (optional) | `SIGNPATH_ARTIFACT_CONFIGURATION` | default `initial` |

The GitHub artifact sent to SignPath is a ZIP that contains `NourOS-Setup.exe`, so the SignPath artifact configuration is:

```xml
<?xml version="1.0" encoding="utf-8"?>
<artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
  <zip-file>
    <pe-file path="NourOS-Setup.exe">
      <authenticode-sign />
    </pe-file>
  </zip-file>
</artifact-configuration>
```

Signing keys and tokens never go into this repository or into chat messages.
