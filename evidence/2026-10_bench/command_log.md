# 시험대 설정 및 실행 명령 기록 (2026-10-06)

Pi 4(카메라 송출), Pi 5(버퍼 보드), Windows PC(관제 서버) 시험대를 구성하고 테스트할 때 실행한 주요 명령 기록입니다.

## 1. SSH 및 네트워크 기본 설정

- PC `~/.ssh/config`에 `pi5`(관리용 Wi-Fi `192.168.50.5`), `pi5-wired`(서버 회수용 유선 `192.168.50.4`), `pi4`(`10.42.0.152`, `ProxyJump pi5`) 등록.
- Pi 5에서 카메라 전용망(`eth1`, USB 랜카드) 구성:
  ```bash
  sudo nmcli con add type ethernet ifname eth1 con-name camnet ipv4.method shared ipv4.addresses 10.42.0.1/24 ipv6.method disabled connection.autoconnect yes
  ```
- `/etc/NetworkManager/dnsmasq-shared.d/camnet.conf`에 Pi 4 MAC 주소 고정 할당:
  ```text
  dhcp-host=2c:cf:67:0b:dd:b0,10.42.0.152,asclab-pi-4
  ```
- Pi 5의 유선(`eth0`, `192.168.50.4`)과 무선(`wlan0`, `192.168.50.5`)이 같은 서브넷에 연결될 때 유선 경로로 들어온 패킷이 유선 인터페이스로만 응답하도록 `/etc/sysctl.d/90-bb-arp.conf` 설정(`arp_ignore=1`, `arp_announce=2`) 적용.

## 2. Pi 5 TPM 2.0 (SLB9672) 및 패키지 설정

- 필수 패키지 설치:
  ```bash
  sudo apt-get update
  sudo apt-get -y install tpm2-tools tpm-udev ffmpeg python3-cryptography iperf3 stress-ng mmc-utils rsync git jq gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gir1.2-gst-rtsp-server-1.0 python3-gi
  ```
- `/boot/firmware/config.txt`에 SPI 및 SLB9670/9672 오버레이 추가 후 재부팅:
  ```ini
  [all]
  dtparam=spi=on
  dtoverlay=tpm-slb9670
  ```
- `asclab` 계정을 `tss` 그룹에 추가(`sudo usermod -aG tss asclab && sudo udevadm trigger`)한 뒤 `tpm2_selftest -f`, `tpm2_getcap properties-fixed`, `tpm2_getrandom 32`로 동작 확인.

## 3. Pi 4 카메라 RTSP 송출 데몬 구성

- 카메라(`imx219`) 인식 확인 및 GStreamer RTSP 패키지 설치:
  ```bash
  rpicam-hello --list-cameras
  sudo apt-get install gstreamer1.0-tools gstreamer1.0-libcamera gir1.2-gst-rtsp-server-1.0
  ```
- `rtsp_cam.py` 및 `/etc/systemd/system/cam-rtsp.service` 등록 후 활성화:
  ```bash
  sudo systemctl daemon-reload && sudo systemctl enable --now cam-rtsp
  ```
- 카메라망 주소(`rtsp://10.42.0.152:8554/cam`)에서 1920x1080 25fps 4 Mbps H.264 스트림 송출 확인.

## 4. 버퍼 보드(Pi 5) 및 관제 서버(PC) 구동

- PC에서 서버 키쌍(X25519) 생성:
  ```bash
  python bb_server.py init
  ```
- 서버 공개키(`server_pk.raw`)와 보드 데몬 코드를 Pi 5에 배치한 뒤 `./bb_setup.sh` 실행:
  - `/etc/bb/`(환경 설정 및 서버 공개키), `/var/lib/bb/buf`(암호화 조각 저장 폴더), `/run/bb/stage`(RAM 임시 분할 폴더) 구성
  - TPM 내부 서명 키(`0x81000002`, ECC P-256 ECDSA) 생성 및 공개키(`/var/lib/bb/sign_pub.pem`) 추출
  - `bb-recorder.service`, `bb-sealer.service`, `bb-live-fw.service`, `bb-live.service` 활성화
- PC에서 보드 서명 공개키 및 초기 카운터(16) 등록 후 회수 루프 실행:
  ```bash
  python bb_server.py enrol
  python -u bb_server.py run
  ```
- Pi 4 Wi-Fi 경로에서 Pi 5 실시간 중계 포트(`8554`) 접속 시 nftables 방화벽(`bb_live.nft`)에 의해 차단되고, 관제 PC(`192.168.50.9`)에서만 접근 허용되는지 확인.
