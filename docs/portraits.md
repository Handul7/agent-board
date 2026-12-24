# Agent portraits

The seven default images are included in `dashboard/`. The firmware includes the corresponding built-in animation frames.

| RODI | JARVIS | YUL | LUDWIG | ANNE | ARGOS | DOTS |
| --- | --- | --- | --- | --- | --- | --- |
| ![Rodi](../dashboard/rodi.png) | ![Jarvis](../dashboard/jarvis.png) | ![Yul](../dashboard/yul.png) | ![Ludwig](../dashboard/ludwig.png) | ![Anne](../dashboard/anne.png) | ![Argos](../dashboard/argos.png) | ![Dots](../dashboard/dots.png) |

## Replace a portrait

1. Open **Board settings**, select the square or round board, and open **Agent portraits**.
2. Select a character slot and choose a PNG, JPEG, or WebP file up to 5 MB. Review the preview before saving.
3. Select **Replace portrait**. The dashboard stores the image for that board and sends it over USB or Wi-Fi. Select **Restore default portrait** to bring back the character's built-in animation.

An image with a transparent background, a centered subject, and a few strong colors works well. The full image is scaled to fit a 64 × 40 pixel canvas. Use a landscape crop close to 8:5 and check that small details remain visible. The board displays custom portraits as still images. Task state colors, text, and alerts continue to update.

Updates require a board running firmware from this repository. The host resends saved images when the board connects after a restart.

## 한국어

**보드 설정 → 에이전트 이미지**에서 캐릭터 칸과 이미지 파일을 선택하고 미리보기를 확인하세요. **이미지 교체**를 누르면 선택한 보드에 USB 또는 Wi-Fi로 전송합니다. **기본 이미지 복원**은 원래 애니메이션을 다시 적용합니다.

투명 배경 PNG와 가로가 조금 긴 8:5 비율을 권장해요. 64 × 40픽셀 안에 들어가도록 이미지 크기를 자동으로 조정합니다. 사용자 이미지는 정지 그림으로 표시되고, 작업 상태와 알림은 계속 갱신됩니다.
