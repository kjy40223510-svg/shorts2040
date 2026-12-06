"""5단계: YouTube Data API v3 업로드.

최초 1회 (본인 구글 계정으로 직접):
  1) console.cloud.google.com → 프로젝트 생성 → 'YouTube Data API v3' 사용
  2) OAuth 동의 화면: 외부, 테스트 사용자에 본인 Gmail 추가
  3) 사용자 인증 정보 → OAuth 클라이언트 ID(데스크톱 앱) → JSON을 client_secret.json 으로 저장
  4) python uploader.py --auth   → token.json 생성

공개 범위는 YT_PRIVACY (기본 private). 주의: 감사(audit)를 통과하지 않은 API 프로젝트로
올린 영상은 YouTube가 비공개로 고정할 수 있다. 공개 자동화는 감사 신청 후 YT_PRIVACY=public.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

import config

CLIENT_SECRET = config.BASE_DIR / "client_secret.json"
TOKEN_FILE = config.BASE_DIR / "token.json"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.force-ssl"]  # 댓글 작성
CATEGORY_ID = "22"  # People & Blogs. 정보성이면 "26"(Howto & Style)도 가능


class UploadError(RuntimeError):
    pass


def credentials(interactive: bool = False):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES) if TOKEN_FILE.exists() else None
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
            return creds
        except Exception as exc:
            print(f"[upload] 토큰 갱신 실패: {exc}")
    if not interactive:
        raise UploadError("YouTube 인증이 없습니다. `python uploader.py --auth` 를 먼저 실행하세요.")
    if not CLIENT_SECRET.exists():
        raise UploadError("client_secret.json 이 없습니다. uploader.py 상단 1~3단계를 먼저 하세요.")
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent")
    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    print(f"[upload] 인증 완료 → {TOKEN_FILE.name}")
    return creds


def build_body(script: dict, privacy: str) -> dict:
    title = script["title"].strip()
    if "#shorts" not in title.lower():
        title = f"{title} #Shorts"
    tags = [h.lstrip("#") for h in script.get("hashtags", []) if h.lstrip("#")]
    desc = script.get("description", "").strip() + "\n\n" + " ".join(script.get("hashtags", []))
    status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}
    if config.YT_AI_DISCLOSURE:
        status["containsSyntheticMedia"] = True
    return {"snippet": {"title": title[:100], "description": desc[:4900], "tags": tags[:15],
                        "categoryId": CATEGORY_ID, "defaultLanguage": "ko", "defaultAudioLanguage": "ko"},
            "status": status}


def upload(video: Path, script: dict, privacy: str | None = None, post_comment: bool = True) -> dict:
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    privacy = privacy or config.YT_PRIVACY
    yt = build("youtube", "v3", credentials=credentials(), cache_discovery=False)
    body = build_body(script, privacy)
    try:
        req = yt.videos().insert(part="snippet,status", body=body,
                                 media_body=MediaFileUpload(str(video), mimetype="video/mp4", resumable=True))
        resp = None
        while resp is None:
            status, resp = req.next_chunk()
            if status:
                print(f"[upload] {int(status.progress() * 100)}%")
    except HttpError as exc:
        if exc.resp.status == 403 and b"quota" in exc.content.lower():
            raise UploadError("YouTube API 일일 할당량 초과 - 내일 다시 시도") from exc
        raise UploadError(f"업로드 실패: {exc}") from exc

    vid = resp["id"]
    result = {"video_id": vid, "url": f"https://youtube.com/shorts/{vid}", "privacy": privacy,
              "title": body["snippet"]["title"], "uploaded_at": dt.datetime.now().isoformat(timespec="seconds")}
    if post_comment and script.get("pinned_comment"):
        try:  # API로 '고정'은 불가 → 댓글만 작성, 고정은 스튜디오에서
            yt.commentThreads().insert(part="snippet", body={"snippet": {
                "videoId": vid, "topLevelComment": {"snippet": {"textOriginal": script["pinned_comment"]}}}}).execute()
            result["comment_posted"] = True
        except Exception as exc:
            print(f"[upload] 댓글 작성 실패(무시): {exc}")
            result["comment_posted"] = False
    print(f"[upload] 완료 {result['url']} ({privacy})")
    return result


if __name__ == "__main__":
    config.setup_console()
    ap = argparse.ArgumentParser(description="YouTube 업로드 / 최초 인증")
    ap.add_argument("--auth", action="store_true", help="브라우저로 구글 계정 인증 → token.json")
    ap.add_argument("folder", nargs="?", type=Path, help="short.mp4 + script.json 이 있는 output 폴더")
    ap.add_argument("--privacy", choices=["private", "unlisted", "public"])
    a = ap.parse_args()
    if a.auth:
        credentials(interactive=True)
    if a.folder:
        rec = a.folder / "upload.json"
        if rec.exists():
            raise SystemExit(f"이미 업로드됨: {json.loads(rec.read_text(encoding='utf-8'))['url']}")
        s = json.loads((a.folder / "script.json").read_text(encoding="utf-8"))
        r = upload(a.folder / "short.mp4", s, a.privacy)
        rec.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
