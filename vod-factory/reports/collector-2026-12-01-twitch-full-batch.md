# Verified Twitch downloads · 2026-12-01

Collector `codex-tft-vision-cloud` registered all three Twitch IDs before acquiring video bytes. Each file completed, matched Twitch duration, and decoded a frame near the beginning, middle, and end. Video is 1920 × 1080 at 60 FPS.

| Source | Twitch duration | Bytes retained | SHA-256 |
| --- | ---: | ---: | --- |
| [Kiyoon 2945289666](https://www.twitch.tv/videos/2945289666) | 7:59:00 | 28,394,862,752 | `7736b78d516f8777a7ca88a2f18d1099e4e23db0ca26f46fdd1391d6e17fd468` |
| [setsuko 2942091425](https://www.twitch.tv/videos/2942091425) | 1:34:55 | 4,369,571,364 | `3b575fa9a121dbd71d1af9ff714bf3caffafcc2fb0abf0f93e800691049d47cd` |
| [robinsongz 2936454956](https://www.twitch.tv/videos/2936454956) | 2:52:47 | 7,986,118,273 | `63b44fab53ce5d8ccbccac211996f7848dc0b9f6ff3500829cd26b7d56077d4e` |

Kiyoon was retained in its original MPEG-TS container. Setsuko and robinsongz were remuxed to MP4. The source recordings are kept outside Git.

The Kiyoon 25:00–25:20 core already has a verified 1,560-frame clip including context and an existing claim. The initial Extra High request returned an error. No semantic result has been accepted. Samples bracket the first match opening between 00:34 and 00:35, and show the player eliminated by 27:33. These are preliminary review points. Match boundaries and labels across the three full VODs are still pending.
