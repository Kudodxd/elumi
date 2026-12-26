// Chạy trong chính trang YouTube, vì chỉ ở đó mới gọi được hàm của trình phát.
// content.js hỏi bằng sự kiện "mandich-ask" và "mandich-captions".
'use strict';
(() => {
  const player = () => document.getElementById('movie_player');

  addEventListener('mandich-ask', () => {
    const response = player()?.getPlayerResponse?.();
    const list = response?.captions?.playerCaptionsTracklistRenderer;
    const detail = JSON.stringify({
      id: response?.videoDetails?.videoId,
      tracks: (list?.captionTracks || []).map((t) => ({
        url: t.baseUrl, lang: t.languageCode, auto: t.kind === 'asr',
      })),
      // Video lồng tiếng có nhiều đường tiếng, đường gốc có mã kết thúc bằng ".4", ví dụ "ja.4".
      spoken: response?.streamingData?.adaptiveFormats
        ?.find((f) => f.audioTrack?.id.endsWith('.4'))?.audioTrack.id.split('.')[0],
      main: list?.audioTracks?.[list.defaultAudioTrackIndex || 0]?.defaultCaptionTrackIndex,
    });
    dispatchEvent(new CustomEvent('mandich-tracks', { detail }));
  });

  // Bật một phụ đề (hoặc tắt, khi detail rỗng) như người dùng chọn trong menu.
  addEventListener('mandich-captions', (event) => {
    const track = event.detail ? JSON.parse(event.detail) : {};
    if (event.detail) player().loadModule('captions');
    player().setOption('captions', 'track', track);
  });
})();
