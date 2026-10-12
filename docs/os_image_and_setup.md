# OS 정보와 시험대 설정 전제

## 사용한 OS

- Pi 5: Raspberry Pi OS Lite (64-bit), Debian 13 "trixie"
- Pi 4: 기존 데스크톱 환경이 있는 OS를 사용했다. Lite 설치로 확인된 것은 아니다.
- Pi 5: 2026-09-15 배포판 `2026-09-15-raspios-trixie-arm64-lite.img.xz`
  - 공식 SHA-256: `cdf4f3bfac35ae947b46e4e767f935453810549779ac3290e05a6754aee627e5`
  - 출처: https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-09-15/
- 커널(실측): Pi 5 6.18.50, Pi 4 6.18.39
- SD 카드 기록: Raspberry Pi Imager(장치 Raspberry Pi 5, 호스트 이름·사용자·Wi-Fi·SSH 공개키 지정)
- 이미지 파일 자체는 크기 때문에 저장소에 포함하지 않는다.

## 신규 장비에서 먼저 확인할 사항

아래 순서는 당시 설정을 요약한 기록이다. 새 TPM과 새 OS에 그대로 실행할 수 있는 완전한 설치 스크립트는 아니다.

- Pi 5의 `asclab` 계정과 `/home/asclab/bb` 코드 배치, TPM 접근 권한, SSH 키 접속이 필요하다. PC의 `pi5` 별칭은 시험대 주소를 가리켜야 한다.
- `bb_setup.sh`는 기존 TPM 저장 부모 키 `0x81000001`과 NV 카운터 `0x1500001`에 의존한다. 신규 TPM에는 이 객체를 별도로 준비해야 한다. 당시 객체 생성 과정은 8월 시험 출력과 `device_cache.py`에 기록돼 있다. 이미 사용 중인 키·NV를 초기화하거나 재정의해서는 안 된다.
- Pi 5에는 `server_pk.raw` 공개키만 배치한다. 서버 비밀키는 PC에 보관한다.
- Pi 4에는 `rtsp_cam.py`, `cam-rtsp.service`와 영상 관련 패키지를 별도로 설치해야 한다. 아래 Pi 5 설치 스크립트가 카메라까지 설정하지는 않는다.
- `bb_setup.sh`가 설치하는 서비스는 recorder·sealer 두 개다. `bb-live.service`, `bb-live-fw.service`, `bb_live.py`, `bb_live.nft`는 별도 배치가 필요하다.
- PC에는 Python과 `cryptography`가 필요하다. OS 이미지 파일 해시는 공식 배포본의 식별값이며, 설치된 SD 전체의 해시가 아니다.

## 당시 설정 순서 요약

1. SD 카드 기록 후 부팅, SSH 접속.
2. `code/2026-10_bench/pi5/system_setup.sh`의 설정(TPM 켜기, 카메라망, ARP 분리, 저널 보관) 적용 후 재부팅.
3. 필요 패키지: `tpm2-tools tpm-udev ffmpeg python3-cryptography gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gir1.2-gst-rtsp-server-1.0 python3-gi mmc-utils iperf3`
4. 서버(PC)에서 `python bb_server.py init`으로 서버 키쌍 생성, 공개키를 `server_pk.raw`로 Pi 5에 복사.
5. Pi 5에서 `./bb_setup.sh` (TPM 서명 키 0x81000002 생성, 서비스 설치) 실행.
6. 서버에서 `python bb_server.py enrol` (보드 서명 공개키 등록), 이후 `python bb_server.py run`.
7. `sudo systemctl enable --now bb-recorder bb-sealer bb-live-fw bb-live` (Pi 5), `cam-rtsp` (Pi 4).

## 주소(시험대)

| 기기 | 주소 |
|---|---|
| 카메라 Pi 4 | 카메라망 10.42.0.152 |
| 버퍼 보드 Pi 5 | 카메라망 10.42.0.1(USB 랜카드), 서버 경로 192.168.50.4(유선), 관리 192.168.50.5(Wi-Fi) |
| 서버 PC | 192.168.50.9 |
