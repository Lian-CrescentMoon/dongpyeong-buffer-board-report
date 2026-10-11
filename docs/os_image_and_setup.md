# OS 이미지와 설정 재현 절차

## 사용한 OS (Pi 5, Pi 4 공통 계열)

- Raspberry Pi OS Lite (64-bit), Debian 13 "trixie"
- Pi 5: 2026-09-15 배포판 `2026-09-15-raspios-trixie-arm64-lite.img.xz`
  - 공식 SHA-256: `cdf4f3bfac35ae947b46e4e767f935453810549779ac3290e05a6754aee627e5`
  - 출처: https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-09-15/
- 커널(실측): Pi 5 6.18.50, Pi 4 6.18.39
- SD 카드 기록: Raspberry Pi Imager(장치 Raspberry Pi 5, 호스트 이름·사용자·Wi-Fi·SSH 공개키 지정)
- 이미지 파일 자체는 크기 때문에 저장소에 포함하지 않는다.

## 설치 순서

1. SD 카드 기록 후 부팅, SSH 접속.
2. `code/2026-10_bench/pi5/system_setup.sh` 의 설정(TPM 켜기, 카메라망, ARP 분리, 저널 보관) 적용 후 재부팅.
3. 필요 패키지: `tpm2-tools tpm-udev ffmpeg python3-cryptography gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gir1.2-gst-rtsp-server-1.0 python3-gi mmc-utils iperf3`
4. 서버(PC)에서 `python bb_server.py init` 으로 서버 키쌍 생성, 공개키를 `server_pk.raw` 로 Pi 5 에 복사.
5. Pi 5 에서 `./bb_setup.sh` (TPM 서명 키 0x81000002 생성, 서비스 설치) 실행.
6. 서버에서 `python bb_server.py enrol` (보드 서명 공개키 등록), 이후 `python bb_server.py run`.
7. `sudo systemctl enable --now bb-recorder bb-sealer bb-live-fw bb-live` (Pi 5), `cam-rtsp` (Pi 4).

## 주소(시험대)

| 기기 | 주소 |
|---|---|
| 카메라 Pi 4 | 카메라망 10.42.0.152 |
| 버퍼 보드 Pi 5 | 카메라망 10.42.0.1(USB 랜카드), 서버 경로 192.168.50.4(유선), 관리 192.168.50.5(Wi-Fi) |
| 서버 PC | 192.168.50.9 |
