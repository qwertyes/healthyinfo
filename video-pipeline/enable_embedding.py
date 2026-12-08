"""채널에 이미 올라간 영상 중 퍼가기 금지인 것을 퍼가기 허용으로 바꾼다.

사용법:
  python enable_embedding.py          # 바꿀 영상 목록만 출력 (변경 없음)
  python enable_embedding.py --apply  # 실제로 변경
  python enable_embedding.py --apply --limit 150  # 최대 150개만 변경 (영상당 할당량 50 소모, 일일 10,000)

videos.update 는 status 를 통째로 덮어쓰므로, 기존 공개 상태·예약 시간·라이선스 등을 그대로 다시 보낸다.
"""
import sys

from youtube_upload import get_authenticated_service

KEEP_FIELDS = ("privacyStatus", "license", "publicStatsViewable", "selfDeclaredMadeForKids", "containsSyntheticMedia")


def main(apply: bool, limit: int | None) -> None:
    yt = get_authenticated_service(credentials_file="credentials.json")
    ch = yt.channels().list(part="contentDetails,snippet", mine=True).execute()["items"][0]
    print(f"채널: {ch['snippet']['title']}")
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]

    ids, token = [], None
    while True:
        r = yt.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=50, pageToken=token).execute()
        ids += [i["contentDetails"]["videoId"] for i in r["items"]]
        token = r.get("nextPageToken")
        if not token:
            break

    targets = []
    for k in range(0, len(ids), 50):
        r = yt.videos().list(part="status,snippet", id=",".join(ids[k:k + 50])).execute()
        targets += [v for v in r["items"] if not v["status"].get("embeddable", False)]

    print(f"전체 {len(ids)}개 중 퍼가기 금지 {len(targets)}개")
    for v in targets:
        print(f"  {v['id']}  [{v['status']['privacyStatus']}]  {v['snippet']['title']}")

    if not apply:
        print("\n(미리보기) 실제로 바꾸려면 --apply 를 붙여 다시 실행하세요.")
        return

    if limit is not None:
        targets = targets[:limit]
    ok = 0
    for v in targets:
        st = {f: v["status"][f] for f in KEEP_FIELDS if f in v["status"]}
        if v["status"].get("publishAt") and st.get("privacyStatus") == "private":
            st["publishAt"] = v["status"]["publishAt"]
        st["embeddable"] = True
        try:
            yt.videos().update(part="status", body={"id": v["id"], "status": st}).execute()
            ok += 1
        except Exception as e:  # 한 개 실패해도 나머지는 계속
            print(f"  ❌ {v['id']} 실패: {e}")
    print(f"\n✅ {ok}/{len(targets)}개 퍼가기 허용으로 변경 완료")


if __name__ == "__main__":
    lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    main("--apply" in sys.argv, lim)
