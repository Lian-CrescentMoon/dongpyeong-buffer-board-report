# 동평기술 CCTV 영상 버퍼 보드 · 보안 저장 실증 및 시험대 기록

최근 갱신일: 2026-12-05

국립금오공과대학교 전자공학부 이학준 교수 연구실에서 연구실 구성원들과 함께 동평기술의 **PoE UPS 내장형 CCTV 영상 버퍼 옵션 보드**용 임시 저장 기능을 개발하고 라즈베리파이 시험대로 사전 실증한 기록입니다. 학부연구생 박지원은 안전한 임시 저장 기능 개발을 이끌고 변조·위조·중간 삭제·재전송된 영상 기록이 서버에서 거부되는지 시험했으며, 실험 근거 대조와 개발 보고서 작성을 담당했습니다.

이 보드는 CCTV 카메라와 관제 서버 사이에서 영상을 임시 보관합니다. 세 가지 목표를 두고 설계했습니다.

1. 관제망이 끊겨도 최소 8시간분 영상을 보드에 보관하고, 연결이 복구되면 서버가 빠짐없이 회수합니다.
2. 보드나 저장장치가 탈취되더라도 관제 서버의 복호화 비밀키 없이는 저장된 영상을 복호화할 수 없도록 합니다(HPKE + AES-256-GCM 봉투 암호화).
3. 암호화 영상의 누적 SHA-256 해시 사슬과 TPM 2.0(Infineon SLB9672) 서명·단조 카운터로 위변조, 중간 삭제, 과거 상태 재전송을 서버에서 탐지합니다.

시험대는 **카메라 송출(Raspberry Pi 4)**, **버퍼 보드(Raspberry Pi 5 + SLB9672 TPM)**, **관제 서버(Windows PC)** 세 부분으로 나누어 구성했습니다. 목표 구조와 배선·데이터 형식·키 구조는 [도해 모음](figures/)과 [OS 및 설정 기록](docs/os_image_and_setup.md)에 정리했습니다.

---

## 지금 끝난 일과 근거

### 1. 개발 보고서 (`2026-10-29-v16`, 과거판 보존)

최신 보고서는 **2026-10-29-v16**(16쪽)입니다. `2026-10-12-v12` 원문을 바탕으로 장 참조 두 곳(`2.5절`의 `6절 참조`, `5장 표`의 `2절 본문 보충`)만 정정하고, 표지·머리말 날짜와 자동 쪽 번호를 바로잡았으며, 1장 끝에 전체 구조 흐름도를 추가했습니다. `v1`~`v15`와 이전 검토본은 그대로 보존했습니다.

- 최신 보고서: [한/글 보고서 (`2026-10-29-v16.hwp`)](report/전수검토/2026-10-29-v16.hwp) · [PDF 보고서 (`2026-10-29-v16.pdf`)](report/전수검토/2026-10-29-v16.pdf) · [보고서 원고 (`2026-10-29-v16.md`)](report/전수검토/2026-10-29-v16.md)
- 참고 검토본: [v12 → v13 수정 대조본 (`HWP`)](report/전수검토/수정대조/2026-10-12-v14.hwp) · [수정 대조본 (`PDF`)](report/전수검토/수정대조/2026-10-12-v14.pdf) · [승인·반려 메모 검토본 (`v12`)](report/전수검토/메모검토/2026-10-12-v12.hwp)

### 2. 1단계 모의 시험 — TPM 2.0 및 암호 설계 검증 (2026-08-15, 합성 데이터)

Pi 4와 Infineon SLB9672 TPM에서 합성 데이터로 암호·서명·공격 탐지·단위 처리 시간을 시험했습니다.

| 시험 항목 | 확인된 결과 | 근거 |
|---|---|---|
| TPM 신원·EK 인증서 | SLB9672 인식, RSA·ECC EK 공개키 일치 및 Infineon 루트 CA 체인 검증 `OK` | [01_tpm_probe_and_identity.txt](evidence/2026-08_tpm/01_tpm_probe_and_identity.txt) · [02_ek_certificate_chain.txt](evidence/2026-08_tpm/02_ek_certificate_chain.txt) · [02b_ek_verification_supplement.txt](evidence/2026-08_tpm/02b_ek_verification_supplement.txt) · [ek_chain_original.txt](evidence/rewrite_v5/ek_chain_original.txt) |
| AK 자격 활성화 | EK 연동 자격 복구(난수 일치) 및 위조 AK 이름 거부 확인 | [03_ak_credential_activation.txt](evidence/2026-08_tpm/03_ak_credential_activation.txt) |
| PCR 조건부 키 봉인 | PCR 16 변경 시 LUKS 키 개봉 거부 확인(단, 부팅 측정·보안 부팅 미연계로 초기 경고 출력) | [04_luks_tpm_seal.txt](evidence/2026-08_tpm/04_luks_tpm_seal.txt) |
| 봉투 암호화·검증 | 1 MB 합성 조각 20개·앵커 4개 복호화 및 TPM 서명 검증 통과(초기 DER 형식 처리 오류 수정 후) | [05_envelope_encrypt_verify.txt](evidence/2026-08_tpm/05_envelope_encrypt_verify.txt) · [device_cache.py](code/2026-08_prototype/device_cache.py) · [server_verify.py](code/2026-08_prototype/server_verify.py) |
| 공격 4종 및 장치 복호 | 암호문 1비트 변조, 서버 공개키 위조+사슬 재계산, 중간 조각 삭제, 과거 카운터 재전송 거부 확인 | [06_attack_simulations.txt](evidence/2026-08_tpm/06_attack_simulations.txt) · [attacks.py](code/2026-08_prototype/attacks.py) |
| 단위 처리 시간 | 2 MB 합성 조각 암호화 중앙값 **53.0 ms**(약 **37.7 MB/s**), NV 증가·읽기 **435.3 ms**, ECDSA 서명 **393.3 ms** | [07_performance.txt](evidence/2026-08_tpm/07_performance.txt) |

### 3. 2단계 실제 카메라 연동 시험대 검증 (2026-10-06, Pi 4 + Pi 5 + PC)

Pi 4 카메라(1920×1080, 25 fps, 목표 4 Mbps H.264)와 Pi 5 버퍼 보드, PC 관제 서버를 연동해 **실시간 중계(RTSP)**와 **상시 저장·봉인(RAM 4초 분할 → 암호화·해시 사슬 → 60초 주기 TPM 앵커 → SD 원자적 저장 → 5초 주기 서버 SSH 회수·검증 후 ACK 및 5분 경과 시 삭제)** 두 경로를 분리 구현했습니다.

- **연속 운용 검증 결과**: 영상 조각 **953개**(4초 조각 수 환산 약 63.5분)와 TPM 서명 앵커 **64개**(단조 카운터 16 → 80)를 서버에서 전수 검증·복호화하고 `953번`까지 수신 확인했습니다(`records_ok=953`, `anchors_ok=64`, `last_seq=953`, `anchored_seq=953`, `acked_seq=953`, 보존된 서버 로그 내 검증 경보 `0건`).
  - 최종 상태·로그: [server_state_final.json](evidence/2026-10_bench/logs/server_state_final.json) · [server_1904-1955.log](evidence/2026-10_bench/logs/server_1904-1955.log) · [server_1952-0116.log](evidence/2026-10_bench/logs/server_1952-0116.log)
- **밀린 영상 회수 및 버퍼 상태 관측**: `19:02:04` 기록에서 밀린 조각 **29개(60.0 MB)**와 앵커 **2개**를 **5.1초**에 검증했고, `19:53:51` 상태에서는 보관 조각 **76개(157.4 MB, 미확인 7개, 폐기 0개)**가 기록됐습니다.
  - 발췌 출력·명령 기록: [oct_selected_output.txt](evidence/rewrite_v5/oct_selected_output.txt) · [command_log.md](evidence/2026-10_bench/command_log.md)
  - 영상 확인 이미지: [카메라 RTSP 정지 화면](evidence/2026-10_bench/images/camera_rtsp_snapshot_1755.jpg) · [복호화 장면 모음](evidence/2026-10_bench/images/decrypted_frames_contact_sheet.jpg)
- **시험대 구현 코드**: [카메라 송출 (`pi4/`)](code/2026-10_bench/pi4/) · [버퍼 보드 (`pi5/`)](code/2026-10_bench/pi5/) · [관제 서버 (`server/`)](code/2026-10_bench/server/)

---

## 진행 중인 일과 남은 확인

현재 라즈베리파이 시험대는 추가 실험 없이 당시 코드와 원출력을 보존한 상태입니다. 보고서 `6.2절`에 기록된 시험 종료 구간(`20:03`경 이후 연결 실패 반복, `20:05:53` 마지막 앵커 확인 후 `20:08`경부터 연결 끊김 지속)의 원인 구분과 원본 프레임 단위 재생 시간 대조는 실환경 검증에서 다시 확인해야 합니다.

### 남은 장기·장애 실환경 검증 (미완료)

1. **관제망 단절 장기 복구 시험**: 카메라 연결은 유지하고 관제망을 10분·1시간·8시간 차단한 뒤 모든 조각의 복구, 프레임 누락 여부, 밀린 데이터 해소 시간 측정.
2. **보드 및 서버 정전 반복 시험**: 녹화·암호화·앵커 작성 중 전원 차단(20회 이상)과 서버 검증·수신 확인 전후 정전 시 손실 구간과 자동 복구 여부 검증.
3. **저장 공간 포화 시험**: 현재 [bb_sealer.py](code/2026-10_bench/pi5/bb_sealer.py)는 남은 공간이 `2 GiB`(`BB_MIN_FREE_MB=2048`) 미만이면 새 조각을 버리고 기존 조각을 보존하나, 새 조각이 없으면 앵커를 만들지 않아 서명 기반 폐기 경보가 지연될 수 있음 → 조기 포화 시험과 별도 상태 보고 경로 검증 필요.
4. **장시간 쓰기 내구성과 RTC 오차 시험**: 외부 시간 동기화 없이 연속 기록 시 RTC 오차 및 저장장치 쓰기량 측정(4 Mbps 기준 8시간 14.4 GB·하루 43.2 GB, 8 Mbps 기준 8시간 28.8 GB·하루 86.4 GB의 영상 데이터 쓰기량 발생).

### 제품 적용 전 보완 필요 사항

- TPM 서명 키의 부팅 상태 정책·인증 비밀 설정 및 EK/AK 기반 장치 등록(`TPM2_Certify`) 연계
- 보드 내 서버 공개키 파일 보호 및 서버 측 마지막 카운터·등록 공개키 상태 보호
- 서버에서 앵커 검증 완료 전 복호화 파일 분리 및 영구 저장 동기화 후 수신 확인(ACK) 반환
- 실시간 RTSP 중계 구간의 전송 보호 적용 및 제품용 보드(eMMC 수명·보안 부팅·PoE 전원·UPS 데이터 인터페이스) 선정

---

## 다음 작업

1. **동평기술 현장 적용 사양 협의**: 카메라 채널 수·코덱·최대 비트레이트(4 vs 8 Mbps), 관제/VMS 연동 방식, 최소 보관 시간(5분) 적정성, 저장 공간 포화 시 보존 우선순위, 장애 허용 손실 시간, 타깃 하드웨어 및 UPS 인터페이스 확정.
2. **1순위 실환경 장기·장애 시험 수행**: 프레임 번호·외부 시각을 표시한 비교 기준 영상을 준비해 관제망 10분·1시간·8시간 단절, 보드·서버 반복 정전, 저장 공간 포화 시험 실행 및 결과 기록.
3. **README 상태 동기화**: 시험이나 보고서 작업으로 프로젝트 상태가 실제로 바뀌면 담당자가 이 `README.md`의 최근 갱신일, 완료 근거 링크, 남은 확인, 다음 작업을 함께 갱신합니다.

---

## 자료 위치와 공개 범위

| 경로 | 보관 내용 |
|---|---|
| [report/전수검토/](report/전수검토/) | 최신 보고서(`2026-10-29-v16`) 및 보존된 이전 버전(`v1`~`v15`), 수정 대조본·메모 검토본 |
| [code/2026-08_prototype/](code/2026-08_prototype/) | 8월 TPM·봉투 암호화·공격 모의 시험 코드 |
| [code/2026-10_bench/](code/2026-10_bench/) | 10월 Pi 4 카메라·Pi 5 버퍼 보드·PC 서버 시험대 코드 및 서비스 설정 |
| [evidence/2026-08_tpm/](evidence/2026-08_tpm/) | 8월 TPM 신원·AK·LUKS·봉투 암호화·공격·성능 원출력 (`01`~`07`) |
| [evidence/2026-10_bench/](evidence/2026-10_bench/) | 10월 명령 기록, 서버 로그(`1904-1955`, `1952-0116`), 최종 상태 JSON, 공개키, 장면 이미지 |
| [evidence/rewrite_v5/](evidence/rewrite_v5/) | 원본 구조도, EK 인증서 체인 원출력, 10월 발췌 출력 |
| [figures/](figures/) | 보고서 도해 6종 및 HTML 원본 |
| [docs/os_image_and_setup.md](docs/os_image_and_setup.md) | 시험대 OS 이미지 해시와 당시 설정 순서 요약 |

관제 서버 복호화 비밀키, SSH 개인키, 복호화된 원본 영상 전체 파일, 내부 작업·행정 문서는 이 공개 저장소에 포함하지 않고 내부 환경에만 보관합니다.
