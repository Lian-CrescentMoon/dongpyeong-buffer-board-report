# Pi 명령 기록 (동평기술 시험대)

Pi 4·Pi 5 에 보낸 명령과 PC 에서 한 일(파일 수정·화면 캡처·웹 검색·망 스캔)을 시간순으로 적는다.
읽기만 하는 확인은 묶어서 적고, 무언가를 바꾸는 명령은 그대로 적는다.

## 2026-10-06 오전~오후, 기기 설정 전 (PC 에서 한 일)

- 이 세션의 작업 폴더를 `학교\연구실\동평기술` 로 옮겼다(사용자 지시).
- 10:52 Imager 화면을 보려고 데스크톱 화면을 캡처했다(스크린샷 1장 + 창 목록 읽기). Imager 운영체제 목록은 공식 목록 파일(downloads.raspberrypi.com)을 받아 읽어 확인했다.
- 웹: LetsTrust TPM 설치 방향·Pi 5 쿨러 주의(buyzero, The Pi Hut 사진), Adafruit 스태킹 헤더 사양을 검색·열람. 앱 안의 브라우저로 아이씨뱅큐에서 스태킹 헤더를 검색하고 상품 페이지를 읽었다(로그인·장바구니 없음).

## 2026-10-06

### PC (이 컴퓨터)

- 10:5x `~/.ssh/config` 에 `pi5` 항목 추가(호스트 asclab-pi-5, 키 `id_ed25519_asclab_pi4`). 16:2x HostName 을 `192.168.50.5` 로 바꿈(.local 이름이 이 PC 에서 안 풀림).
- 16:5x `~/.ssh/config` 의 `pi4` 항목을 `HostName 10.42.0.152` + `ProxyJump pi5` 로 바꿈(원래 `asclab-pi-4.local`).
- 14:0x·16:1x·16:4x Pi 를 찾으려고 연구실 유선(192.168.63.0/24)과 ASUS Wi-Fi(192.168.50.0/24)에 ping 을 한 번씩 보내고, 22번 포트(SSH)에 접속해 첫 줄(배너)만 읽었다. 로그인 시도는 없었다.

### Pi 5 (asclab-pi-5, Wi-Fi 192.168.50.5)

읽기만 한 확인(16:19~16:44): `hostname`, `/proc/device-tree/model`, `/etc/os-release`, `uname -r`, `uptime`, `vcgencmd get_throttled / measure_temp / pmic_read_adc / get_config`, 팬·온도 sysfs, `timedatectl`, RTC `battery_voltage`·`charging_voltage`, `ip -br addr`, `lsusb`, `config.txt` 읽기, `lsblk`, `df`, `free`, `cloud-init status`, SD 카드 ID(`/sys/block/mmcblk0/device/*`), `/etc/sudoers.d` 목록, `journalctl --list-boots`, `dmesg | grep tpm`.

바꾼 것:

1. 16:28 (사용자가 직접 실행) `/etc/sudoers.d/010_asclab-nopasswd` — 비밀번호 없는 sudo.
2. 16:29 `~/setup/stage1.sh` 를 올려 백그라운드 실행. 내용:
   ```
   sudo apt-get update
   sudo apt-get -y full-upgrade
   sudo apt-get -y install tpm2-tools ffmpeg python3-cryptography iperf3 stress-ng mmc-utils rsync git jq
   ```
   로그 `~/setup/stage1.log`. 16:34 Pi 5 가 재부팅돼 중단 → 16:40 `sudo dpkg --configure -a` 뒤 재실행(내려받기 재시도 `Acquire::Retries=5` 추가), 로그 `~/setup/stage1b.log`, 16:41 끝(오류 0).
3. 16:29 `/boot/firmware/config.txt` 를 `config.txt.orig-2026-10-06` 으로 백업하고 끝에 4줄 추가(재부팅 때 적용됨):
   ```
   # 2026-10-06 LetsTrust TPM (SLB9672) on GPIO 17-26 via jumper wires, SPI0 CE1
   [all]
   dtparam=spi=on
   dtoverlay=tpm-slb9670
   ```
4. 16:40 `sudo mkdir -p /var/log/journal` + `sudo systemctl restart systemd-journald` — 재부팅해도 시스템 기록이 남게(재부팅 원인 추적용).
5. 16:44 `sudo apt-get install tpm-udev`, `sudo usermod -aG tss asclab`, `sudo udevadm trigger` — root 가 아니어도 TPM 을 쓸 수 있게.
   TPM 확인(읽기·난수만, 키·카운터는 건드리지 않음): `tpm2_getrandom`, `tpm2_selftest -f`, `tpm2_getcap properties-fixed / handles-persistent / handles-nv-index`, `tpm2_getrandom 32` 300회.
6. 16:4x 카메라망 연결 추가:
   ```
   sudo nmcli con add type ethernet ifname eth1 con-name camnet ipv4.method shared ipv4.addresses 10.42.0.1/24 ipv6.method disabled connection.autoconnect yes
   ```
7. 16:49 `sudo apt-get install tcpdump` 후 `sudo tcpdump -i eth1` 로 15초 관찰(Pi 4 주소 찾기).
8. 16:5x `/etc/NetworkManager/dnsmasq-shared.d/camnet.conf` 생성 — Pi 4 주소 고정:
   ```
   dhcp-host=2c:cf:67:0b:dd:b0,10.42.0.152,asclab-pi-4
   ```

### Pi 4 (asclab-pi-4, 카메라망 10.42.0.152 / Wi-Fi 192.168.50.223)

읽기만 함(16:50): `hostname`, 모델, `os-release`, `uname -r`, `uptime`, `ls ~/tpm-lab`, `rpicam-hello --list-cameras`, `systemctl get-default`, 데스크톱 패키지 수, `ip -br addr`, `nmcli`, `sudo -n true`, `config.txt` 의 camera 줄, `dmesg | grep imx219`, `vcgencmd get_camera`, `who`. 바꾼 것 없음.

- 카메라 재연결 전 `ssh pi4 'sudo poweroff'` — Pi 4 안전 종료. 12초 뒤 Pi 5 에서 `ping 10.42.0.152` 무응답·eth1 링크 끊김으로 꺼짐 확인.
- 17:52 카메라 확인(읽기): `rpicam-hello --list-cameras` → `imx219` 인식, `dmesg | grep imx219`.
- 17:53 설치: `sudo apt-get install gstreamer1.0-tools gstreamer1.0-libcamera gir1.2-gst-rtsp-server-1.0`(없던 3개만, 공식 저장소).
- 17:54 인코더 시험 8초(파일 저장 없음): `gst-launch-1.0 libcamerasrc ! 1920x1080 25fps NV12 ! v4l2h264enc (4 Mbps, 키프레임 25장마다) ! h264parse ! fakesink`.
- 17:54 카메라 데몬 설치·실행:
  - PC 의 `동평기술\bench\pi4\rtsp_cam.py` → Pi 4 `~/cam/rtsp_cam.py` (scp)
  - PC 의 `동평기술\bench\pi4\cam-rtsp.service` → `sudo install -m 644 ... /etc/systemd/system/cam-rtsp.service`
  - `sudo systemctl daemon-reload && sudo systemctl enable --now cam-rtsp` — 부팅 때 자동 실행, 죽으면 5초 뒤 재시작.
  - 결과: `rtsp://10.42.0.152:8554/cam` (카메라망 주소에서만 대기, Wi-Fi 쪽 미노출), 1080p 25fps 4 Mbps.

### Pi 5 — 카메라 수신 확인 (17:55)

- `ffprobe rtsp://10.42.0.152:8554/cam` → h264 Constrained Baseline 1920x1080 25fps.
- `ffmpeg -i rtsp://... -frames:v 1 /tmp/snap_pi4cam.jpg` → 첫 장은 거의 검정(카메라가 접속 때 켜져 밝기 자동 조절 전).
- `ffmpeg ... -ss 5 -frames:v 1 /tmp/snap_pi4cam2.jpg` → 정상(평균 밝기 93/255). 두 장 모두 PC scratchpad 로 복사해 사용자에게 보냄.

## 2026-10-06 18:55~19:06 3·4단계 — 버퍼 프로그램(Pi 5)과 서버(PC)

### PC
- 8월 검증 코드 복사(수정 없음): `prototype/hpke_min.py`, `cache_lib.py` → `bench/pi5/`, `bench/server/` (+ `make_server_key.py`).
- 새로 쓴 파일: `bench/pi5/` = `bb_sealer.py`, `bbctl.py`, `bb_setup.sh`, `bb-recorder.service`, `bb-sealer.service`, `bb.env`, `bb-tmpfiles.conf`, `bb_live.py`, `bb-live.service`, `bb_live.nft`, `bb-live-fw.service` / `bench/server/` = `bb_server.py`. `py_compile` 문법 검사 통과.
- 18:59 `python bb_server.py init` → 서버 열쇠 한 쌍(X25519) `D:/dongpyeong_bench/server/keys/server_sk.raw`·`server_pk.raw` (동기화 폴더 밖).
- 18:59 `python bb_server.py enrol` → Pi 5 TPM 서명 공개키를 `keys/board_sign_pub.pem` 에 고정, 카운터 기준 16, `state.json` 생성.
- 19:00, 19:02 `python bb_server.py once` 수동 2회(6개 + 29개 조각 검증).
- 19:04 터미널 탭이 60초 안에 안 떠서 대신 `Start-Process python -u bb_server.py run` (창 없음, PID 22048) — 로그 `D:/dongpyeong_bench/server/server.log`, 오류 `server.err.log`. PC 재부팅 때 멈춤.
- 19:03 `ffprobe rtsp://192.168.50.5:8554/live` (PC 에서 실시간 창구 확인).

### Pi 5
- 18:59 `scp` → `~/bb/` 10개(코드·설정·서버 공개키) 후 `./bb_setup.sh`:
  - `/etc/bb/`(bb.env, server_pk.raw), `/var/lib/bb/buf`, `/etc/tmpfiles.d/bb.conf`(→ `/run/bb`, `/run/bb/stage` RAM 폴더)
  - TPM 서명 키 새로 만듦: `tpm2_create -C 0x81000001 -G ecc256:ecdsa-sha256 -a "fixedtpm|fixedparent|sensitivedataorigin|userwithauth|noda|sign"` → `tpm2_load` → `tpm2_evictcontrol -C o ... 0x81000002`(영구 저장). 공개키만 `tpm2_readpublic -f pem` → `/var/lib/bb/sign_pub.pem`.
  - 서비스 파일 설치(`bb-recorder`, `bb-sealer`), `systemctl daemon-reload`.
- 18:59 `sudo systemctl enable --now bb-recorder bb-sealer` — 부팅 때 자동 실행.
- 19:02 `sudo apt-get install gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gir1.2-gst-rtsp-server-1.0 python3-gi`.
- 19:03 실시간 창구: `/etc/bb/bb_live.nft`(8554 포트는 127.0.0.1·192.168.50.9 만 허용), `bb-live-fw.service`, `bb-live.service` 설치 → `sudo systemctl enable --now bb-live-fw bb-live`.
- TPM 카운터 `0x1500001`: 첫 서명 17, 이후 1분마다 +1(서명할 때마다 증가).

### Pi 4
- 19:03 Wi-Fi 쪽에서 `bash -c "</dev/tcp/192.168.50.5/8554"` 접속 시도 → 차단 확인(방화벽 시험). 바꾼 것 없음.

## 2026-10-06 19:46~19:47 Pi 5 쿨링팬 확인 (사용자 질문 "팬이 안 도는데 정상이야?")
- 읽기: `vcgencmd measure_temp`(47.7°C), 팬 단계 0/4·0 rpm, 팬 기준 온도 `thermal_zone0/trip_point_*` = 50/60/67/75°C(110°C 위험).
- 부하 시험: `stress-ng --cpu 4 --timeout 120s` 를 백그라운드로 돌리며 5초마다 온도·회전수 읽기 → 5초 54.3°C 1단계 2727 rpm, 10초 55.4°C 2772 rpm 에서 멈춤.
- 정리 명령의 `pkill -f "stress-ng --cpu"` 가 같은 문자열이 든 내 명령 셸까지 끝내 SSH 가 끊김(exit 255). 다시 접속해 `pgrep -x stress-ng` = 0 확인. 녹화·잠금·실시간 서비스 active, throttled=0x0, 버퍼 정상(seq 715, acked 700).
- 교훈: 원격 정리는 `pkill -x 이름` 또는 PID 로. `pkill -f` 는 자기 명령 줄과 겹치는 문자열을 쓰지 말 것.

## 2026-10-06 19:50~19:53 Pi 5 유선 연결(사용자가 ASUS 공유기 LAN 포트에 연결) 후 경로 정리
- 읽기: `ip -br addr`, `ip route`, `nmcli` → eth0 = 192.168.50.4/24(1 Gb/s, 기본 경로 metric 101), wlan0 = 192.168.50.5/24(metric 600), 같은 서브넷.
- Pi 5: `/etc/sysctl.d/90-bb-arp.conf` 생성(`net.ipv4.conf.{all,default}.arp_ignore=1`, `arp_announce=2`) → `sudo /usr/sbin/sysctl --system`. 같은 망에 포트가 둘이라 각 포트가 자기 주소에만 ARP 응답하게 함 → 유선 주소로 오는 통신은 반드시 랜선을 지남.
- PC: `~/.ssh/config` 에 `pi5-wired`(192.168.50.4) 추가. 서버 루프 재시작: PID 22048 종료 → 로그 `server_1904-1955.log` 로 보존 → `BB_HOST=pi5-wired` 로 새 PID 35112.
- 확인: Pi 5 `tcpdump -ni any 'tcp dst port 22 and SYN'` → `eth0 In IP 192.168.50.9 > 192.168.50.4.22` (서버 접속이 유선으로 들어옴). `ip route get 192.168.50.9` → dev eth0. 관리 접속(`pi5`)은 192.168.50.5(Wi-Fi) 유지.
