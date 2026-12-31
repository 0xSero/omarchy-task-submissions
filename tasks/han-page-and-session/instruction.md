On an English page, 骨 looks Japanese in one browser and Simplified Chinese in another on the same Chinese desktop. The wrong form also shows up in a code block when the page supplies its own fallback font. Repair only `/app/50-omarchy.conf`, the regional part of this reduced Omarchy Fontconfig stack.

Try these from `/app`:

```sh
./probe sans-serif en zh-CN 9aa8
./probe 'monospace,Noto Serif CJK JP' en zh-CN 9aa8
fc-match -f '%{family}\n' 'serif:lang=en|zh-Hant,zh-CN:charset=9aa8'
```

The first two should resolve to Noto Sans CJK SC and Noto Sans Mono CJK SC. The last should use Noto Serif CJK TC. The probe prints the substituted languages and families (s = strong, w = weak), then the actual face. Use `-` to omit a language. Fontconfig can add a weak locale on its own.

**Region selection**

If the page has a recognized regional tag, honor it. Otherwise use the session's regional tag, falling back to JP if neither supplies one. The probe supplies strings, with a weak session hint. Applications can also supply language sets as in the last example. A comma separates values in priority order. A pipe joins tags inside one value. Each value has at most one regional tag. There is at most one CJK preference after the page, either supplied by the application or added from the locale.

| Suffix | Recognized tags (also accept lowercase) |
| --- | --- |
| JP | ja, ja-JP |
| KR | ko, ko-KR |
| SC | zh, zh-CN, zh-SG, zh-Hans, zh-Hans-CN |
| TC | zh-TW, zh-Hant, zh-Hant-TW |
| HK | zh-HK, zh-MO, zh-Hant-HK, yue, yue-HK |

CJK inputs use the tags listed above. Other languages such as en, fr or kok are neutral. Preserve the language list, spelling, order and bindings, including any locale supplied by Fontconfig.

**Family order**

For each generic below, keep the normal Liberation substitution in `fonts.conf` and put one strong regional fallback immediately after it. Leave every other requested family in its original place and binding. An explicit Han face ahead of a generic must still win. A face behind it must not steal the glyph. Keep Latin text in the preferred Latin face. Each generic occurs at most once. With no generic, leave the family list alone.

| Generic | Normal face | Regional fallback, plus the suffix above |
| --- | --- | --- |
| sans-serif | Liberation Sans | Noto Sans CJK |
| serif | Liberation Serif | Noto Serif CJK |
| monospace | Liberation Mono | Noto Sans Mono CJK |

The isolated configuration, probe source and fonts are already installed. Do not change the applications, fonts or global configuration.
