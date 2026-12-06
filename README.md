# PoE UPS 내장형 CCTV 영상 버퍼 보드 (동평기술 산학 과제)

갱신일: 2026-12-06

관제망이 끊겼을 때 카메라와 관제 서버 사이에서 영상을 암호화해 임시 보관하고, 연결이 복구되면 위변조 여부를 검증해 회수하는 버퍼 보드 사전 실증 기록입니다. 국립금오공과대학교 전자공학부 이학준 교수님 연구실에서 동평기술 과제로 진행했으며, 학부연구생 박지원이 임시 저장·검증 기능 구현과 공격 시험, 결과 보고서 작성을 담당했습니다.

## 설계 목표와 시험대 구성

1. 망 단절 시 최소 8시간분 영상을 보드에 저장하고 복구 후 서버로 자동 회수
2. 보드나 저장장치가 탈취되더라도 서버 비밀키 없이는 복호화할 수 없도록 HPKE + AES-256-GCM 봉투 암호화 적용
3. 누적 SHA-256 해시 사슬과 TPM 2.0(Infineon SLB9672) 서명·단조 카운터로 영상 변조, 중간 삭제, 과거 상태 재전송 탐지

시험대는 카메라 송출용 Raspberry Pi 4, 버퍼 보드 역할의 Raspberry Pi 5(SLB9672 TPM 장착), 관제 서버 역할의 Windows PC로 구성했습니다. 전체 구조와 배선·OS 설정은 [도해 모음](figures/)과 [OS 및 설정 기록](docs/os_image_and_setup.md)에 정리되어 있습니다.

## 주요 실증 결과와 근거

### 1. 결과 보고서 (`2026-10-29-v16`)

- 최종 보고서(16쪽): [HWP 보고서](report/전수검토/2026-10-29-v16.hwp) · [PDF 보고서](report/전수검토/2026-10-29-v16.pdf) · [Markdown 원고](report/전수검토/2026-10-29-v16.md)
- 이전 검토본 기록: [v12→v13 수정 대조본 (HWP)](report/전수검토/수정대조/2026-10-12-v14.hwp) · [수정 대조본 (PDF)](report/전수검토/수정대조/2026-10-12-v14.pdf) · [메모 검토본 (v12)](report/전수검토/메모검토/2026-10-12-v12.hwp)

### 2. 1단계 단위 검증 — TPM 2.0 및 암호·공격 탐지 시험 (2026-08-15)

Raspberry Pi 4와 Infineon SLB9672 TPM 환경에서 합성 데이터로 암호화, 서명, 공격 4종 차단, 단위 처리 시간을 확인했습니다.

| 시험 항목 | 결과 요약 | 관련 코드 및 로그 |
| --- | --- | --- |
| TPM 신원·EK 인증서 | SLB9672 인식, RSA·ECC EK 공개키 일치 및 Infineon 루트 CA 체인 검증 통과 | [01_tpm_probe_and_identity.txt](evidence/2026-08_tpm/01_tpm_probe_and_identity.txt) · [02_ek_certificate_chain.txt](evidence/2026-08_tpm/02_ek_certificate_chain.txt) · [02b_ek_verification_supplement.txt](evidence/2026-08_tpm/02b_ek_verification_supplement.txt) · [ek_chain_original.txt](evidence/rewrite_v5/ek_chain_original.txt) |
| AK 자격 활성화 | EK 연동 자격 복구(난수 일치) 및 위조 AK 이름 거부 확인 | [03_ak_credential_activation.txt](evidence/2026-08_tpm/03_ak_credential_activation.txt) |
| PCR 조건부 키 봉인 | PCR 16 변경 시 LUKS 키 개봉 거부 확인 (보안 부팅 미연계 상태) | [04_luks_tpm_seal.txt](evidence/2026-08_tpm/04_luks_tpm_seal.txt) |
| 봉투 암호화·검증 | 1 MB 합성 조각 20개·앵커 4개 복호화 및 TPM 서명 검증 통과 | [05_envelope_encrypt_verify.txt](evidence/2026-08_tpm/05_envelope_encrypt_verify.txt) · [device_cache.py](code/2026-08_prototype/device_cache.py) · [server_verify.py](code/2026-08_prototype/server_verify.py) |
| 공격 4종 차단 | 암호문 1비트 변조, 서버 공개키 위조+사슬 재계산, 중간 조각 삭제, 과거 카운터 재전송 모두 거부 확인 | [06_attack_simulations.txt](evidence/2026-08_tpm/06_attack_simulations.txt) · [attacks.py](code/2026-08_prototype/attacks.py) |
| 단위 처리 시간 | 2 MB 조각 암호화 중앙값 53.0 ms(약 37.7 MB/s), NV 카운터 증가·읽기 435.3 ms, ECDSA 서명 393.3 ms | [07_performance.txt](evidence/2026-08_tpm/07_performance.txt) |

### 3. 2단계 카메라 연동 연속 운용 시험 (2026-10-06)

Pi 4 카메라(1920×1080, 25 fps, 4 Mbps H.264), Pi 5 버퍼 보드, PC 관제 서버를 연결해 실시간 RTSP 중계와 상시 암호화·봉인 저장(RAM 4초 분할 → 암호화·해시 사슬 → 60초 주기 TPM 앵커 → SD 원자적 저장 → 5초 주기 서버 회수·검증 후 ACK 및 5분 경과분 삭제)을 함께 구동했습니다.

- **연속 운용 검증**: 영상 조각 953개(4초 단위 약 63.5분 분량)와 TPM 서명 앵커 64개(단조 카운터 16→80)를 서버에서 전수 검증·복호화하고 953번까지 수신 확인했습니다(`records_ok=953`, `anchors_ok=64`, 검증 경보 0건).
  - 상태 및 서버 로그: [server_state_final.json](evidence/2026-10_bench/logs/server_state_final.json) · [server_1904-1955.log](evidence/2026-10_bench/logs/server_1904-1955.log) · [server_1952-0116.log](evidence/2026-10_bench/logs/server_1952-0116.log)
- **지연 회수 및 버퍼 관측**: 19:02:04 구간에서 밀린 조각 29개(60.0 MB)와 앵커 2개를 5.1초 만에 검증·회수했고, 19:53:51 시점에는 보관 조각 76개(157.4 MB, 미확인 7개, 폐기 0개) 상태를 확인했습니다.
  - 실행 기록 및 화면: [발췌 출력](evidence/rewrite_v5/oct_selected_output.txt) · [명령 기록](evidence/2026-10_bench/command_log.md) · [RTSP 스냅샷](evidence/2026-10_bench/images/camera_rtsp_snapshot_1755.jpg) · [복호화 프레임 모음](evidence/2026-10_bench/images/decrypted_frames_contact_sheet.jpg)
- **구현 코드**: [카메라 송출 (`pi4/`)](code/2026-10_bench/pi4/) · [버퍼 보드 (`pi5/`)](code/2026-10_bench/pi5/) · [관제 서버 (`server/`)](code/2026-10_bench/server/)

## 남은 검증과 제품화 과제

10월 6일 시험 종료 구간(20:03 이후 연결 끊김 반복)의 원인 분리와 원본 프레임 단위 재생 시간 대조, 장기 장애 시험은 다음 단계로 남아 있습니다.

1. **관제망 장기 단절 복구 시험**: 관제망을 10분·1시간·8시간 차단한 뒤 전체 조각 회수 시간과 프레임 누락 여부 측정
2. **반복 정전 시험**: 녹화·암호화·앵커 생성 및 서버 수신 확인 중 전원 차단(20회 이상) 시 손실 범위와 자동 복구 확인
3. **저장 공간 포화 시험**: 현재 [bb_sealer.py](code/2026-10_bench/pi5/bb_sealer.py)는 여유 공간이 2 GiB 미만일 때 기존 조각 보호를 위해 새 조각 생성을 멈추는데, 이때 새 앵커도 생성되지 않아 폐기 경보가 지연될 수 있는 문제를 보완하고 조기 포화 시험 수행
4. **장시간 쓰기 내구성과 RTC 오차 확인**: 외부 시간 동기화가 끊긴 상태의 RTC 오차 누적 및 eMMC/SD 쓰기 수명 검토 (4 Mbps 기준 하루 약 43.2 GB 쓰기 발생)
5. **양산 보드 사양 확정**: 동평기술과 타깃 하드웨어, 최대 비트레이트(4 vs 8 Mbps), PoE/UPS 인터페이스, 키 보호 정책(`TPM2_Certify` 및 보안 부팅 연계) 협의

## 디렉터리 구조

| 경로 | 내용 |
| --- | --- |
| [report/전수검토/](report/전수검토/) | 결과 보고서(`2026-10-29-v16`) 및 이전 판본(`v1`~`v15`) |
| [code/2026-08_prototype/](code/2026-08_prototype/) | 8월 TPM·봉투 암호화·공격 모의 시험 코드 |
| [code/2026-10_bench/](code/2026-10_bench/) | 10월 Pi 4·Pi 5·PC 시험대 코드 및 서비스 설정 |
| [evidence/2026-08_tpm/](evidence/2026-08_tpm/) | 8월 TPM 신원·AK·LUKS·암호화·공격·성능 시험 원출력 (`01`~`07`) |
| [evidence/2026-10_bench/](evidence/2026-10_bench/) | 10월 명령 기록, 서버 로그, 최종 상태 JSON, 공개키, 캡처 이미지 |
| [evidence/rewrite_v5/](evidence/rewrite_v5/) | 구조도, EK 인증서 체인 원출력, 10월 시험 발췌 출력 |
| [figures/](figures/) | 보고서 도해 6종 및 HTML 원본 |
| [docs/os_image_and_setup.md](docs/os_image_and_setup.md) | 시험대 OS 이미지 해시와 환경 설정 요약 |

관제 서버 복호화 비밀키, SSH 개인키, 복호화된 실영상 원본 파일은 공개 저장소에 포함하지 않습니다.
