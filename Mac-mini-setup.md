# 에이전트 보드 사용 안내

사각형과 원형 보드의 화면, 연결 방식, 마지막 응답, 레이아웃 적용 상태를 확인합니다. Mac mini에서 실행하며, 두 보드의 배치와 제스처를 각각 저장합니다. 모델에 맞는 펌웨어를 올린 보드는 USB 또는 외부 Wi-Fi로 설정을 받습니다.

## Mac mini에서 처음 설치

1. 저장소를 내려받고 프로젝트 폴더에서 `python3 remote_setup.py start`를 실행합니다. 대시보드만 설치하려면 `install`을 사용하세요. Python 3.9 이상과 Apple Command Line Tools의 Swift 컴파일러를 사용합니다.
2. Codex를 실행하고 설정의 **Hooks**에서 추가된 AgentScreen 항목을 확인해 신뢰로 표시합니다. 콘솔은 같은 사용자 계정에 로그인하면 시작됩니다.
3. [로컬 콘솔](http://127.0.0.1:8787/)을 엽니다. Mac mini의 **시스템 설정 → 에너지**에서 디스플레이가 꺼져 있을 때 자동 잠자기 방지를 켜고 로그인 세션을 유지합니다.
4. 보드를 나중에 연결하려면 Mac mini에 USB로 꽂고 `python3 remote_setup.py board`를 실행합니다. 모델을 알아보고 완성된 펌웨어를 올립니다.
5. 잘 안 되면 `python3 remote_setup.py check`로 상태를 확인하세요. 지우려면 `python3 remote_setup.py uninstall`을 실행합니다. 보드 설정까지 지우려면 `--all`을 붙입니다.

## 외부에서 연결

1. Mac mini의 공식 Tailscale 앱에 로그인하고 MagicDNS 및 HTTPS를 사용할 수 있게 설정합니다.
2. `python3 remote_setup.py tailscale`을 실행합니다. Tailscale의 승인 화면이 나오면 해당 계정에서 완료합니다. Mac 앱과 다른 Tailscale CLI가 잡힌 경우 `--cli /Applications/Tailscale.app/Contents/MacOS/Tailscale`을 붙입니다.
3. 이 명령은 보드용 Funnel HTTPS 443과 관리자용 비공개 Serve HTTPS 8443을 설정합니다. 콘솔 외부 주소는 명령 출력과 웹앱 하단에서 확인합니다. 외부 브라우저는 맥미니와 같은 Tailscale 계정에 연결해 엽니다. ESP32는 2.4GHz Wi-Fi에서 Funnel로 직접 연결합니다.
4. 보드를 Mac mini에 USB로 연결한 다음 `python3 remote_setup.py pair-square /dev/cu.usbmodem…`을 실행합니다. 원형은 `pair-round`를 사용합니다. Wi-Fi 이름과 비밀번호는 터미널에서 입력합니다. 보드와 API 사이의 인증 정보는 설정 과정에서 USB로 직접 전달됩니다. USB 브리지가 포트를 사용 중이면 보드 등록 전에 브리지를 잠시 중지하고 등록을 마친 뒤 다시 시작합니다.

펌웨어를 직접 고쳐 올리려면 [펌웨어 가이드](docs/firmware.md)를 확인하세요.

## 노트북에서 상시 호스트로 옮기기

1. 작업 수집, 대시보드, Tailscale 중계를 같은 Mac mini에서 실행합니다. 새 호스트에서 Codex 훅을 검토하고 신뢰로 표시합니다. 표시되는 작업은 해당 호스트의 에이전트 작업입니다. 콘솔은 로그인 후 시작되므로 Mac mini를 재부팅했다면 사용자 로그인을 완료하세요. 화면 잠자기와 시스템 잠자기는 별도로 설정합니다.
2. Mac mini의 최종 Tailscale 기기 이름을 먼저 정하고 Funnel을 설정합니다. 원형과 사각형 모두 이 호스트의 대시보드에서 Wi-Fi를 등록합니다. 기존 Wi-Fi 설정을 보존하는 `wifi_setup.update_endpoint`를 사용한다면, 보드에 저장된 인증 토큰과 새 호스트의 보드별 토큰도 같아야 합니다. 이 함수는 접속 URL만 변경합니다. 토큰을 새로 만들었다면 Wi-Fi 등록을 다시 진행하세요.
3. 두 보드를 충전기에 연결하고 이전 노트북의 USB 작업 전송과 중계 서비스를 중지합니다. 대시보드에서 두 모델을 각각 선택해 **Wi-Fi 연결됨**, 최근 응답 시각, 설정 적용 확인을 봅니다. 화면이 잠든 뒤에도 응답 시각이 계속 갱신되는지 확인합니다.
4. 두 보드를 확인한 뒤 예전 전용 중계기 등록을 정리합니다. 일반 노트북의 Tailscale 기기와 전용 중계기는 별도 항목일 수 있습니다. 기존 Cloudflare Tunnel을 옮겼다면 새 호스트의 커넥터를 확인한 다음 이전 호스트의 커넥터를 중지합니다. 운영 중인 Tailscale 기기 이름을 바꾸면 Funnel 주소도 바뀔 수 있으므로 두 보드의 접속 주소를 함께 갱신하세요.

개인 `state/remote.json`, 보드 토큰, Tunnel 토큰, 채팅 데이터와 로그는 공개 저장소에 포함하지 않습니다. 호스트 이전에 필요한 설정은 저장소 밖에서 별도로 백업하고, 보드별 화면·버튼·제스처 설정도 함께 보존하세요.

## 매일 사용

- 보드 카드의 **화면 켜기** 또는 **화면 끄기**로 바로 제어합니다. 매일 예약을 쓰는 동안에는 다음 예약 시각에 자동 설정으로 돌아갑니다.
- **화면 → 밝기·절전·예약**에서 밝기 1–100%, 매일 쓰는 시간, 자동 절전 시간을 설정한 뒤 **화면 설정 전송**을 누릅니다. 예약은 Mac 시간대를 사용합니다. 기본값은 2분입니다. 화면이 잠들어도 보드는 연결을 유지합니다. 첫 터치나 첫 버튼 입력으로 화면을 깨울 수 있습니다. 예약으로 화면이 꺼진 시간에는 약 30초 동안 켜집니다.
- 실행 중인 작업이 없으면 시각과 날짜, 남은 사용량이 표시됩니다. `python3 remote_setup.py weather Seoul`처럼 도시 이름을 넣어 실행하면 날짜 옆에 바깥 기온도 나옵니다. 계정 없이 Open-Meteo에 30분마다 물어보며, 도시의 대략적인 좌표만 보냅니다. `weather --off`로 끕니다.
- **보드 설정**에서 사각형 또는 원형을 선택합니다. **실물 화면**은 해당 보드가 보고한 화면과 연결 상태를 표시합니다. **디자인 미리보기**에서 상태를 바꿔 색과 배치를 확인할 수 있습니다.
- 새 펌웨어는 보드가 깨어날 때 **전체 현황**을 보여줍니다. 작업 중과 확인 필요는 연동 서비스가 보고한 작업 수이며, 대기는 보드에 표시할 채팅 기준입니다. 확인이 필요한 일이 있으면 주황색 테두리와 상태 글자가 표시됩니다.
- **터치 제스처**에서 좌우 터치와 스와이프, 같은 구역 두 번 터치, 약 0.8초 길게 누르기, 상하 스와이프를 배정한 뒤 **제스처 전송**을 누릅니다. 새 기본값은 좌우 터치로 채팅 이동, 위로 밀어 최근 알림, 아래로 밀어 전체 현황, 길게 눌러 남은 사용량, 두 번 터치로 연결 상태입니다. 이전에 저장한 배정은 **기본값**을 눌러 새 기본값으로 돌릴 수 있습니다. 가운데 단일 탭은 화면 깨우기에 사용할 수 있습니다.
- 가까이 있는 보드는 **연결 → Bluetooth → 페어링 모드 켜기 → Bluetooth 기기 선택**에서 연결합니다. 사각형은 `Agent Board Square`, 원형은 `Agent Board Round`를 선택합니다. Mac이 물으면 보드에 뜬 여섯 자리 코드를 Mac 창에 입력합니다. Web Bluetooth를 지원하는 브라우저에서 화면 상태와 밝기를 확인할 수 있습니다.
- 기본 캐릭터 7종의 투명 PNG와 교체 절차는 [이미지 가이드](docs/portraits.md#한국어)에서 확인하세요. 보드의 기본 애니메이션 프레임은 `firmware/AgentScreen/MotionFrames.h`에 포함되어 있습니다.
- 웹에서 보드의 **화면 배치**를 열고 요소를 끌거나 슬라이더로 조정합니다. **배치 전송**을 누르면 해당 보드의 배치가 저장되고, 보드가 받은 뒤 **보드 적용 확인**이 표시됩니다. 연결이 끊긴 동안 저장하면 다시 연결될 때 전달됩니다.
- **물리 버튼**에서 GPIO18과 BOOT의 짧게·길게, PWR의 짧게 누르기에 동작을 배정하고 **버튼 전송**을 누릅니다. 새 펌웨어에서는 전체 현황과 최근 알림도 고를 수 있습니다. GPIO18이 있는 사각형에서는 초기 배정으로 다음 채팅과 Wi-Fi 설정을 열고, BOOT는 이전 채팅과 연결 상태를 엽니다. 두 모델에서 PWR을 짧게 누르면 화면 방향이 90°씩 바뀝니다. 기동 시 BOOT는 업로드 모드로 들어갑니다.
- 최초 등록을 마친 사각형에서 **Wi-Fi 설정 화면**을 엽니다. 기본 배정은 GPIO18을 약 1.4초 누르는 동작입니다. 휴대폰을 보드에 표시된 `AgentBoard-…` Wi-Fi에 연결하고 화면에 뜬 암호를 입력합니다. 휴대폰 브라우저에서 `http://192.168.4.1/`을 열어 새 2.4GHz Wi-Fi를 입력합니다. 로그인 페이지를 요구하는 공용 네트워크에서는 핫스팟 등 일반 Wi-Fi를 사용합니다.
- Funnel 쪽은 보드별 토큰으로 데이터를 받아가는 엔드포인트입니다. 콘솔은 별도 Serve 주소에서 Tailscale 사용자 신원을 확인합니다. [Tailscale Serve 문서](https://tailscale.com/docs/features/tailscale-serve) · [Funnel 문서](https://tailscale.com/docs/features/tailscale-funnel)
## 에이전트 현황과 알림

- **에이전트 현황** 첫 화면에서 승인 대기와 작업 중인 항목을 확인합니다. 아래의 연결 상세에는 Codex 훅 등록 개수와 마지막 신호, OpenClaw 게이트웨이 응답과 승인 목록 조회 결과가 표시됩니다. **알림함**에는 채팅별 이전 기록이 표시됩니다. Codex의 로컬 채팅이 확인된 경우 원래 채팅을 여는 링크가 제공됩니다. 브라우저 알림을 켜면 페이지가 열린 동안 새 알림을 받을 수 있습니다.
- OpenClaw를 같은 Mac에서 실행 중이면 설치기가 `openclaw`를 찾아 로컬 Gateway에 연결합니다. PATH에 없다면 `python3 remote_setup.py install --openclaw-cli /절대/경로/openclaw`로 지정하세요. 로컬 기본 포트 18789에서 세션 및 실행·플러그인 승인 목록을 주기적으로 읽습니다. 승인은 각 서비스의 원래 화면에서 진행합니다.
- 보드의 7개 슬롯에는 OpenClaw 에이전트가 최대 2개까지 함께 표시됩니다. 최신 펌웨어는 확인된 승인 대기 중 가장 오래 기다린 채팅을 우선 엽니다. 좌우로 다른 채팅을 볼 수 있고, 우선순위가 같은 동안 자동으로 되돌아오지 않습니다. 승인 대기가 해소되면 남은 요청 중 가장 오래된 채팅이 열립니다.
- 이전 버전으로 되돌리려면 `python3 remote_setup.py rollback`을 실행하세요. 되돌린 뒤 다시 업데이트했다면 화면 하단의 **에이전트 현황 켜기**를 누릅니다.


### 캐릭터 움직임

보드 설정에서 **디자인 미리보기 → 에이전트 화면**을 열면 대기, 작업 중, 확인 필요, 완료를 전환해 볼 수 있습니다. 대기 중에는 캐릭터가 숨을 고르고, 작업 중에는 별빛 세 개가 반짝입니다. 확인이 필요하면 물음표 세 개가 나타나고, 완료되면 꽃 세 송이가 차례로 핍니다. 이 화면의 전환은 실제 에이전트의 작업 상태에 영향을 주지 않습니다.

기존 1.75C의 펌웨어를 업데이트할 때도 모델과 파티션 설정을 [펌웨어 가이드](docs/firmware.md)에서 확인하세요.

### Cloudflare에서 개인 대시보드 열기

Cloudflare Access의 Self-hosted 애플리케이션에 대시보드 도메인을 등록하고, 사용할 이메일만 허용하는 정책을 연결합니다. 이메일 일회용 코드 또는 기존 로그인 제공자를 사용할 수 있습니다.

Cloudflare Tunnel의 해당 호스트를 Mac의 `http://127.0.0.1:8789`로 연결합니다. 호스트 헤더를 대시보드 도메인으로 지정하고, `originRequest.access`의 `required`를 `true`로 설정합니다. `teamName`과 `audTag`는 이 Access 애플리케이션의 값이어야 합니다. 커넥터가 Access JWT를 검증한 요청을 대시보드로 전달합니다.

대시보드에서도 JWT 서명을 직접 검증하도록 Mac에서 다음을 실행합니다. 팀 이름은 Zero Trust 대시보드의 팀 도메인(`<팀>.cloudflareaccess.com`) 앞부분이고, AUD는 Access 애플리케이션의 **Application Audience (AUD) Tag**입니다.

```sh
python3 remote_setup.py cloudflare --team <팀 이름> --aud <AUD 태그> --origin https://<대시보드 도메인> --user <허용한 이메일>
```

이 명령은 `state/remote.json`의 `cloudflareTeam`, `cloudflareAud`, `cloudflareOrigin`, `cloudflareUser`를 채웁니다. 이후 대시보드는 서명, AUD, 발급자, 만료 시각, 이메일을 모두 확인한 요청만 받습니다. 팀 이름과 AUD가 없는 이전 설정은 cloudflared의 검증에만 의존하므로 대시보드 하단에 **Access JWT 직접 검증 꺼짐**이 표시됩니다. 연결 토큰은 저장소 밖의 권한 제한 파일에 보관하고, `cloudflared tunnel run --token-file …`로 실행합니다. 호스트 Mac과 커넥터가 켜져 있는 동안 외부에서 같은 작업 상태와 보드 설정에 접근할 수 있습니다. USB·BLE 연결 설정은 보드 가까이에 있는 Mac의 로컬 대시보드에서 진행합니다.

## 보드 토큰 새로 발급

보드는 Funnel 주소에 접속할 때 보드별 토큰을 씁니다. 토큰을 바꾸려면 보드를 USB로 연결하고 실행합니다. 보드가 새 토큰을 저장한 뒤에만 Mac의 토큰이 바뀌고, Wi-Fi 설정은 유지됩니다.

```sh
python3 remote_setup.py rotate-token square   # 원형은 round
```

보드를 잃어버렸다면 `--revoke`를 붙여 Mac의 토큰만 바꿉니다. 이전 토큰은 바로 거부되고, 그 보드는 Wi-Fi 등록(`pair-square`/`pair-round`)을 다시 해야 연결됩니다. 새 토큰을 받으려면 이 변경이 들어간 펌웨어가 필요합니다.

## Wi-Fi로 펌웨어 업데이트

Wi-Fi 업데이트를 지원하는 펌웨어를 USB로 한 번 올린 뒤에는, 새 버전을 케이블 없이 보낼 수 있습니다. 공개된 최신 버전은 `python3 remote_setup.py ota square --latest`로 보냅니다. 직접 빌드한 파일은 다음처럼 보냅니다.

```sh
python3 remote_setup.py ota square <빌드 폴더>/AgentScreen.ino.bin   # 원형은 round
```

Mac이 모델에 맞는 이미지인지 확인하고, Wi-Fi로 연결된 보드가 다음 응답 때 내려받아 검증한 뒤 재시작합니다. 보드에는 **UPDATING**이 표시됩니다. 전원을 연결해 두세요. 진행 상태와 마지막 재시작 원인은 대시보드의 **연결 세부 정보**에서 확인합니다. 빌드 방법과 주의 사항은 [펌웨어 가이드](docs/firmware.md#update-over-wi-fi)를 참고하세요.

## 에이전트 연동 추가

같은 Mac의 에이전트는 아래 명령으로 연결합니다. 해제하려면 `--remove`를 붙이세요.

```sh
python3 remote_setup.py claude        # Claude Code
python3 remote_setup.py muse          # muse 명령 (Muse 앱은 지원하지 않음)
python3 remote_setup.py antigravity   # Antigravity 앱과 agy 명령
```

OpenClaw 외의 도구(Hermes, Orca 등)는 [`agent_sources.py`](agent_sources.py)에 어댑터를 추가해 연결합니다. 방법은 [연동 가이드](docs/integrations.md)를 참고하세요.
