# 시험대 OS 환경 및 설정 요약

## 1. 하드웨어 및 OS 환경

- **버퍼 보드 (Raspberry Pi 5)**
  - OS: Raspberry Pi OS Lite (64-bit, Debian 13 "trixie", `2026-09-15-raspios-trixie-arm64-lite.img.xz`)
  - 커널: Linux 6.18.50
  - 보안 모듈: Infineon OPTIGA TPM SLB9672 (SPI0 CE1 연결)
- **카메라 송출기 (Raspberry Pi 4)**
  - OS: Raspberry Pi OS (64-bit, Linux 6.18.39)
  - 카메라: Raspberry Pi Camera Module v2 (`imx219`, 1080p 25fps H.264)
- **관제 서버 (Windows PC)**
  - Python 3 + `cryptography` 패키지

## 2. 네트워크 구성

| 기기 | 역할 | 인터페이스 및 IP 주소 |
| --- | --- | --- |
| 카메라 (Pi 4) | RTSP 영상 송출 | 카메라 전용망 `10.42.0.152` (`rtsp://10.42.0.152:8554/cam`) |
| 버퍼 보드 (Pi 5) | 녹화, 암호화, 서명, 실시간 중계 | 카메라망 `10.42.0.1` (USB 랜카드) / 서버 회수망 `192.168.50.4` (유선) / 관리망 `192.168.50.5` (Wi-Fi) |
| 관제 서버 (PC) | 암호화 조각 회수, 검증, 복호화 | 서버 회수망 `192.168.50.9` |

## 3. 서비스 구성 및 기동 순서

1. **Pi 5 시스템 설정**: `code/2026-10_bench/pi5/system_setup.sh`로 SPI 및 TPM 오버레이(`tpm-slb9670`), 카메라 전용망(`10.42.0.1/24`), ARP 분리, systemd journal 영구 보관을 설정하고 재부팅합니다.
2. **필수 패키지 설치**:
   ```bash
   sudo apt-get install tpm2-tools tpm-udev ffmpeg python3-cryptography gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gir1.2-gst-rtsp-server-1.0 python3-gi mmc-utils iperf3
   ```
3. **서버 키 생성**: 관제 PC에서 `python bb_server.py init`을 실행해 X25519 키쌍을 만들고, 공개키(`server_pk.raw`)만 Pi 5에 복사합니다.
4. **보드 서명 키 및 데몬 등록**: Pi 5에서 `./bb_setup.sh`를 실행합니다. TPM 부모 키(`0x81000001`) 아래에 서명 키(`0x81000002`)를 생성하고 NV 단조 카운터(`0x1500001`)와 연동하며, `bb-recorder`, `bb-sealer` 서비스를 등록합니다. 실시간 중계용 `bb-live.service`와 방화벽 `bb-live-fw.service`도 함께 활성화합니다.
5. **서버 등록 및 연속 회수 시작**: 관제 PC에서 `python bb_server.py enrol`로 보드 서명 공개키와 초기 카운터 값을 등록한 뒤 `python bb_server.py run`으로 5초 주기 회수 및 검증 루프를 실행합니다.
