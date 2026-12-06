# PoE UPS 내장형 CCTV 영상 버퍼 보드

관제망이 끊겼을 때 카메라에서 들어오는 RTSP 영상을 보드 내부에 암호화해 임시 저장하고, 네트워크가 복구되면 관제 서버에서 위변조 여부를 검증한 뒤 회수하는 버퍼 보드 프로토타입입니다. 동평기술 산학 과제로 라즈베리파이와 TPM 2.0(Infineon SLB9672) 모듈을 이용해 구현하고 테스트했습니다.

![시험대 구조](figures/fig2_bench_mapping.png)

## 구조 및 동작 방식

- **실시간 중계와 녹화 경로 분리**: 카메라(Raspberry Pi 4)에서 1080p 25fps(4 Mbps, H.264) RTSP 스트림을 송출하면, 버퍼 보드(Raspberry Pi 5)는 실시간 중계(`bb-live`)와 상시 녹화(`bb-recorder`, `bb-sealer`)를 별도 데몬으로 처리합니다. 관제망이 끊기거나 실시간 시청을 종료해도 보드 내부 녹화는 중단되지 않습니다.
- **HPKE + AES-256-GCM 암호화**: 영상을 RAM 영역(`/run/bb/stage`)에서 4초 단위 조각으로 자른 뒤, 조각마다 새 256비트 데이터 키를 생성해 AES-256-GCM으로 암호화하고 데이터 키는 관제 서버 공개키(X25519 HPKE)로 감쌉니다. 보드에는 서버 공개키만 배포되므로 SD 카드나 보드가 외부에 노출되어도 저장된 영상을 복호화할 수 없습니다.
- **누적 해시 체인과 TPM 2.0 서명 앵커**: 각 영상 레코드는 직전 레코드까지의 SHA-256 누적 해시와 연결됩니다. 1분마다 최신 누적 해시와 TPM 비휘발성(NV) 단조 카운터 값을 묶어 TPM 내부 서명 키로 ECDSA 서명한 앵커 파일을 생성합니다.
- **서버 검증 및 순차 회수**: 관제 서버(PC)는 5초 주기로 보드에서 미수신 레코드와 앵커를 가져와 해시 체인 연속성, TPM 서명, 카운터 증가 여부를 확인한 뒤 영상을 복호화합니다. 앵커 검증까지 끝난 순번에 대해서만 수신 확인(ACK)을 보내며, 보드는 ACK를 받고 5분이 지난 파일부터 정리합니다.

![암호화 및 회수 순서](figures/fig4_sequence.png)

<details>
<summary>레코드·앵커 포맷 및 TPM 키 계층 구조 보기</summary>

![레코드 및 해시 체인 포맷](figures/fig5_format.png)
![TPM 키 계층 및 신원 검증 구조](figures/fig6_keys.png)

</details>

## 테스트 결과

### 1. TPM 2.0 연동 및 위변조 탐지 단위 테스트 (`code/2026-08_prototype/`)

Raspberry Pi 4와 SLB9672 TPM 모듈에서 EK 인증서 체인 검증, AK 자격 활성화, PCR 16 조건부 키 봉인을 확인하고 암복호화 및 서명 처리 시간을 측정했습니다([`07_performance.txt`](evidence/2026-08_tpm/07_performance.txt)).

| 측정 항목 | 조건 | 실측 중앙값 / 오버헤드 | 비고 |
| --- | --- | --- | --- |
| 영상 조각 암호화 (HPKE + AES-256-GCM) | 2.0 MB (8 Mbps / 2초 기준) | `53.0 ms` (`37.7 MB/s`) | 실시간 대비 38배 여유 |
| TPM NV 단조 카운터 증가 및 읽기 | `tpm2_nvincrement` + 읽기 | `435.3 ms` | 60초 앵커 기준 점유율 `1.48%` |
| TPM ECDSA P-256 서명 | 32B 다이제스트 서명 | `393.3 ms` | 카운터 포함 약 `829 ms/분` |
| 봉투 암호화 저장 오버헤드 | 2,000,000 B 페이로드 | `+374 B` (`0.019%`) | 보드 온도 `44.8°C`, 스로틀링 없음 |

위변조 공격 시나리오 4종을 주입해 서버 검증 단계(`server_verify.py`)에서 모두 거부되는지 확인했습니다([`06_attack_simulations.txt`](evidence/2026-08_tpm/06_attack_simulations.txt)).

| 공격 시나리오 | 주입 방법 | 서버 검증 결과 |
| --- | --- | --- |
| 암호문 변조 | `seg_000012.bin` 암호문 1바이트 반전 | 거부 (`InvalidTag` 및 13번 체인 단절) |
| 공개키 위조 후 체인 재계산 | 서버 공개키로 12번 이후 레코드 위조·재암호화 | 거부 (`anchor@15`, `anchor@20` TPM 서명 체인 불일치) |
| 중간 구간 삭제 | 13·14번 레코드 파일 삭제 | 거부 (`SEQUENCE GAP` 및 체인 단절) |
| 과거 상태 재전송 (롤백) | `min_counter=6` 상태에서 카운터 3·4 유효 앵커 재제출 | 거부 (`counter <= REPLAY` 탐지) |

### 2. 카메라 연동 연속 구동 테스트 (`code/2026-10_bench/`)

Pi 4 카메라, Pi 5 버퍼 보드, Windows PC 관제 서버를 연결해 약 1시간(63.5분) 동안 실시간 중계와 암호화 저장, 서버 회수를 동시에 구동했습니다.

- 총 953개의 영상 레코드(4초 단위)와 64개의 TPM 서명 앵커(NV 카운터 16→80)가 생성되었고, 서버에서 검증 오류나 누락 없이 전량 복호화되었습니다([`server_state_final.json`](evidence/2026-10_bench/logs/server_state_final.json)).
- 회수가 잠시 지연된 구간에서도 보드에 쌓인 29개 레코드(60.0 MB)와 앵커 2개를 5.1초 만에 가져와 검증을 마쳤으며, 복호화된 영상 프레임이 정상 재생되는 것을 확인했습니다([`decrypted_frames_contact_sheet.jpg`](evidence/2026-10_bench/images/decrypted_frames_contact_sheet.jpg)).

![복호화 검증 프레임](evidence/2026-10_bench/images/decrypted_frames_contact_sheet.jpg)

## 저장소 구성

- [`report/`](report/): 개발 결과 보고서 ([PDF](report/동평기술_영상버퍼보드_개발보고서.pdf), [HWP](report/동평기술_영상버퍼보드_개발보고서.hwp))
- [`code/2026-08_prototype/`](code/2026-08_prototype/): TPM 연동, HPKE + AES-GCM 암호화, 위변조 공격 재현 스크립트
- [`code/2026-10_bench/`](code/2026-10_bench/): 카메라 RTSP 송출(`pi4/`), 버퍼 보드 녹화 및 서명 데몬(`pi5/`), 관제 서버 회수 및 검증(`server/`) 코드
- [`evidence/2026-08_tpm/`](evidence/2026-08_tpm/): TPM 신원 확인, 키 봉인, 암복호화, 공격 차단, 처리 시간 측정 로그
- [`evidence/2026-10_bench/`](evidence/2026-10_bench/): 연속 구동 서버 로그, 최종 상태 JSON, 설정 명령 기록, RTSP 및 복호화 프레임 캡처
- [`figures/`](figures/): 전체 구조, 시험대 매핑, 동작 시퀀스, 레코드 포맷 및 키 계층 다이어그램
- [`docs/os_image_and_setup.md`](docs/os_image_and_setup.md): 라즈베리파이 OS 환경 및 네트워크, 서비스 설정 정리
