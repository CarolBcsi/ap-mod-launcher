# Style guide

Read this before every batch. The existing English (acedus/phist_) sets the standard. Where it contradicts itself, the rule below decides.

## 0. Before translating: do-not-localize and data quirks

- **Dev and placeholder text: do not translate as story.** This covers:
  - Chinese dev labels (lines 1–4329 of the first client chunk);
  - `予備`, `仮`, `(廃棄)`, `Skill5 -【】`, `ローグライク_砲塔`;
  - `【実装対象外…】`, `【CBT…】`, `XX草`.
  
  Leave them as they are, or pass them through untouched.
- **Speaker labels are unreliable.**
  - Combat and field barks use voice-slot names (ルミィ, チルル, ベルト, ティティ). They are not story.
  - Many story labels are wrong: 塗山小玉 on Chief or Crucible lines, ティーガ on the dragonkin warrior, シャル for Luruka, and lines 1014–1015 that belong to the Starborn. Translate by context.
  - Some rows have text in the speaker field (415, 4859–4860, 4862, 4872). Facility rows carry internal tags (フレイム, グーグ). Ignore these.
- **Letter replies (letters 552–1311).** The speaker column names the recipient (シャルへ, モーレンお嬢さま, 鷹主さま …). The text is the **Starborn's reply** to that character. Write it in the Starborn's voice, addressing the recipient.
- **Birthdays.** The existing English says "December 15" everywhere, which is wrong. Translate the actual Japanese date.
- **Line 7383.** The male Starborn profile wrongly uses 彼女. Write *him/his*.
- **Typos.**
  - Translate キャラクタークター as "character".
  - Translate エネミー and 敵 alike as "enemy".
  - Keep the mistyped placeholders `{playername}` and `{playName}` exactly as written.

## 1. Voice and register by text type

| Text type | Rule | Example (existing EN) |
|---|---|---|
| **Story dialogue** | Natural, contracted, character-specific English. Keep the speaker's tics (§2). Match the source tense. | 「ここを離れましょう。走れますか？」 → "Let's get away from here. Can you run?" |
| **Inner monologue** | Parenthesized lines are the Starborn's thoughts. Keep the parentheses. | （まえに見たピンクのキボも…） → "(The pink Kibo I saw earlier also…)" |
| **Choice lines** | Short imperative or first-person line, no speaker. | ユースベリーを食べる。 → "Eat the Youthberries." |
| **Narration and summaries** | Third person, past tense, literary but light. Off-screen Starborn actions (～を説明した。) become "You explained…". Xiaoyu event narration is playful and names 小玉 often (→ Xiaoyu). | "Liz stood dazed before the ruins, a large bag on her back." |
| **Quest objectives** | Dictionary-form verbs become imperatives, first word capitalized. Keep `(n/m)` counters. Add a final period only if the Japanese has 。. | 獣人の陣地を守る → "Defend the Beastfolk camp" / マンドラゴンを提出する → "Turn In the Mandragon" |
| **Achievements** | Titles are punny idioms; keep the joke rather than the words. The flavor line is cheering. Kanji-stacking gags (火炎焱, 水沝淼, 木林森) get an English equivalent such as escalating repetition or wordplay. | 一騎当千 → "One Frogremi, a Thousand Foes"; boss pattern 「X、勝負だ！」 → "X, let's settle this!" |
| **Item descriptions** | Literary and elegant, often wry. Keep embedded parables and quotes. Attribution lines start with an em dash and have no quotes. | ――『コロコロ手記：キボの果物』 → "—Korokoro's Notes: Kibo Fruits" |
| **Decor and items** | The fixed boilerplate comes first, then a line break, then warm, lightly humorous lore. | シャルル村風の装飾設備。農園内の適したエリアに設置可能。 → "Charlulu-style decor. Can be placed in a suitable area of the Farm." |
| **Kibo descriptions** | Encyclopedic, present tense, wry. Often end on a humorous twist or a trailing "...". | "A Cabbird fully eroded by Sunya. … In every respect it shows nearly the same traits as a native Fiend." |
| **Profiles** | A title, then third-person prose with dashes and "...". Some end with an attribution ("—Excerpt from a Wingfolk shaman's journal"). Voice-line categories stay fixed (§4). | |
| **Documents** | Imitate the genre: safety notice, wuxia chronicle, folktale, diary, receipt, beastfolk tablet (primitive or comic), dragonkin text (archaic and solemn). Keep censor bars `███`. | |
| **Classical and poetic flavor** (decor 1–16, elemental lines 959–969) | Elevated, compact phrasing. End with "..." or a period, as the source does. | 雲嘯風吟 → "Cloud Roar, Wind Hymn" |
| **Commissions** | First-person villager pleas. Keep each register: rough (しやがって) is blunt slang, report style (確認済み) is terse ("Confirmed."), bounty notices are polite. Keep a speaker prefix such as `パルカ：` as "Palka:" (proposed). | |
| **Skill and effect text** | Precise and formulaic (§4). Use abbreviations: ATK, DEF, DMG, HP, sec/s. | |
| **Menus and buttons** | Title Case for nouns; a single verb for actions. | "Next Level Effect", "Check How to Obtain", "Awaiting Dispatch", "Store", "Go" |
| **System and error messages** | Plain declarative sentences ending with a period. 未解放 → "not unlocked yet". | "This mount cannot fly." / "You are not in a multiplayer dungeon." / "Character placement limit reached." |
| **Chapter blurbs and unlock text** | Blurbs are literary prose. Unlock text: "Unlocked by exploring Sprout Valley and raising your exploration level"; "Unlocks at Star Insight Level 6". | |

## 2. Japanese features

### Punctuation and marks

| Japanese | English |
|---|---|
| 「」 | Double quotes `"…"`. Use single quotes only when nested. |
| 『』 (titles, terms, nicknames, books, techniques) | Double quotes `"Windfort of the Final Hour"`. Do not use italics. Attribution lines take no quotes. |
| 【】 (headers, factors, checks) | Square brackets: 【冷静・普通】 → `[Calm: Normal]` |
| …… | `...` |
| ～ (playful or drawn out) | `~`: "Shopping! Carnival~!", "Gaaa~ quack quack~." |
| ―― / ーー / ── | Em dash `—` |
| ！？ | `?!` |
| Stutter はっ、はい | "Y-Yes" |
| ♪ (Maple, Youyou, Rubina) | Keep `♪` |
| ・ inside a name | `: ` or a hyphen, as the existing English does: 元素反響・火 → "Elemental Resonance: Fire"; 翼衛戦士・モール → "Wingguard Warrior - Mole" |

### Honorifics and address

- Drop さん, 様 and さま after ordinary names: キャスベルさん → "Cathbelle".
- Translate さま on deities and titles as Lord or Lady:
  - 鷹神さま → Lord Hawk God; 大狼さま → Lord Great Wolf;
  - 仙狐さま → Lady Celestial Fox; 御霊さま → Honored Spirits;
  - ソザンカさま → Sozanka.
- Keep ちゃん only on nicknames: ぷーちゃん → "Pu-chan".
- Render 先輩 and 師匠 by role ("senpai" is not used): 師匠 → "Master" (proposed).

**Addressing the player.** Keep these forms distinct.

| Japanese | English | Speaker |
|---|---|---|
| 星臨者 / 星臨者さま / 星臨者さん | Starborn | Most characters, including system text and tips. Use **Starborn** everywhere and never "Starcomer" for these forms. |
| 星臨大人 | Lord Starborn | Lan Xiangzi |
| せーりんしゃ | Starcomer | Abby only (childish mangling) |
| セイちゃん (ruby セイ) | Sei-chan (proposed) | Anais |
| 侠客さん | Knight-Errant (occasionally "Hero") | Xiaoyu |
| 冒険者さん | Adventurer (proposed) | Maple |
| 師匠 | Master (proposed) | Chiyo |
| 大人 | my lord (proposed) | Xiangzi |
| 貴方さま | "you", with politeness carried by the phrasing | Cathbelle |
| ボス | Boss | Lyrica |
| アンタ / アイツ | blunt "you" / "that one" | Terara, Mitty |
| {playerName}閣下 | Your Excellency {playerName} (proposed) | One dignitary |

### First person, endings and verbal tics

Keep the character's voice in English; do not romanize the endings unless the rule says so.

- **Third-person self-reference:** Abby, Nono, Pengpeng, Peipei and Maple refer to themselves by name. Keep it: "Abby will be good."
- **Lumi (ルミィ):** ends with のだ / なのだ / ぞ.
  - Make her bossy, bratty and cute. The existing English drops the ending; use an occasional "I say!" or "I tell you!" and never "nada" or "nano da".
  - She calls herself ルミィさま → "the great Lumi" (proposed) and calls Symphoria シフォン → "Chiffon".
- **Maple (メープル):** にゃ / ニャ / にゃん → "nya", always.
- **Korokoro (コロコロ):** ケロ → ", kero" as in the existing "…like this, kero?". Replace any "ribbit" with this.
- **Pengpeng (ペンペン):** ～ぞっ！ / ～だっ！ in third person.
  - Long vowels written in hiragana (しゅぎょー, らくしょー) become stretched childish spellings: "traaaining", "eeeasy".
  - Her misspellings (クルメ, 綱引き for 割引) need English jokes of the same kind (e.g. "tug-of-war" for "discount" → "dis-cow-nt").
- **Peipei (ペイペイ):** halting, soft, polite third person with "...". Dorm kiai (はっ！ふっ！) → "Hah! Hup!"
- **Abby, Nono, Uchi:** broken, telegraphic speech becomes clipped English: "Nono… go too."
- **Mitty (ミティ):** アタシ, tsundere ("It's not like I…").
- **Terara (テララ):** blunt, with Beastfolk interjections romanized: ウヴァ！ → "Uvah!", ヌッハ！ → "Nuhha!"
- **Village Chief (村長):** わし / じゃ / ほっほ → old-man voice, "Ho ho".
- **Popoi:** ポ → "-po" (proposed). **Cabbirds:** コッコ → "Kokko" (proposed). **Ning Lang:** アル / ネ / ヨ → a light verbal tag, not a caricature.
- **Lyrica:** オイラ, ボス. **Libby:** ～なの → childlike.
- **Lan Xiangzi (蘭香子):** わたくし, ultra-humble, with repeated apologies.
- **Rubina (ルビーナ):** chuunibyou grandiosity. **Nanacha and Cathbelle:** maid keigo (ございます) → formal service English.
- **Wingfolk:** formal and archaic.
- **Archaic speakers** (Mineiva, Starmy of the Fading Light, the Girl of the Library, the Nine-Tailed Fox, the Fox Grandmother) use 我 / 吾輩 / わらわ / 妾 with 汝 / そなた.
  - Use elevated, contraction-free English: "We should not interfere with it."
  - Do not use thou or thee unless it is already established.
- **Chen (wuxia) characters:** four-character idioms and wuxia terms (江湖, 内功, 金城鉄壁, 破竹の勢い, 飛檐走壁, 末将, 九泉) → slightly archaic, punchy English. Render 仙狐 battle cries as they are established: 仙狐ーー爆！破！拳！ → "Immortal Fox— Blast! Ing! Fist!"

### Starborn gender variants

`male¦female` (僕/私, だ/の, きみ/あなた): translate both variants, keep them in the same order, separate them with `¦`, and match the endings. Use `¦` the same way for dropdown options.

### Sounds and special forms

- **Onomatopoeia and Kibo cries:** romanize or adapt playfully: ウォン → "Won...", ガァ～グワグワ～ → "Gaaa~ quack quack~".
- **Kibo cry with a gloss in （）:** keep the cry, then put the translation in parentheses.
- **Fake-ghost うらめしや:** "I~ hate~ you~ all~".
- **Conlang** (Elvish trefi elesse palasi, ikhantare laedor Elenu, Nat Dehoken…, Siy tir persiy…, Nad Nivahran…): leave untranslated.
- **Furigana and ruby** (`<ruby=X>Y</ruby>`):
  - Keep the tag and its `=` attribute unchanged. Translate the Japanese base text: `<ruby=ホークガル>鷹主</ruby>` → `<ruby=ホークガル>Hawk Lords</ruby>`.
  - When the ruby glosses an in-world word (`<ruby=死後の世界>プチェ</ruby>`), romanize the in-world word and translate the gloss.
  - Fixed pairs: 星絆 (スターリンク) = **Star Link**; 妖力 (スーニヤ) = **Sunya**.
- **Translator notes** such as ※イトーン：地名 are hints for you. Do not output them as text.

### Loanwords, numbers and time

- **Katakana loanwords:** translate the meaning: ガード → "Guard", パーティースキル → "Party Skill".
- **Counters:** use natural English: 2点 → "2 pts"; ～回 → "times"; 1本につき → "each"; ★4 stays ★4.
- **Time unit 朔 (a year-length period):** render as **moon(s)**: 百朔 → "a hundred moons", 数朔前 → "some moons ago".
  - Never write "saku".
  - It is not a month. In UI or stat text where "moons" would mislead, write "year".

## 3. Tags and placeholders: never alter them

- **Keep every tag and placeholder byte-for-byte:**
  - `<color=…>`, `<size=…>`, `<b>`, `<i>`, `<s>`, `<ruby=…>…</ruby>`;
  - `<cspace=-0.06em>`, `<pos>`, `<link=explain#N>`, `<img name="…" />`, `<lbcenterDesc>`, `<lbimg>`;
  - `<actionkey…>`, `<shake>`, `<quake>`;
  - `{0}`, `{1}`, `{2}`, `{n}`, `{value}`, `{name}`, `{playerName}`, `{playerlevel}`, `{highlight}`, `%s`, `%d`, `{0}%`.
- **Moving tags:**
  - Color and size tags wrap the same concept as in the Japanese and move with it in English word order: `<color=#fed196>知り合い</color>` → `<color=#fed196>get acquainted</color>`.
  - `<size=22>` marks mumbled trailing text; keep it on the trailing words.
  - `<s>…</s>` marks crossed-out drafts (Katal's letters).
  - Inline speaker labels keep the full wrapper: `<cspace=-0.06em><b><color=…>Name:</color></b></cspace>` (full-width ： → `:`).
- **Line breaks:** in the notes ` / ` stands for a line break (`\n`); empty segments are blank lines.
  - Keep the same number of lines in dialogue and blank lines in long texts.
  - A break may move to a natural point in the English sentence.
- **Event markup:** keep `<size=26><b>◆Header◆</b></size>` and 【】 headers as they are, translating only the text.
- **Element colors are fixed.** Wrap the translated element term ("Fire DMG") in the same tag:

| Element | Tag |
|---|---|
| Fire | `#d25556` |
| Water | `#02a0e9` |
| Ice | `#69c0bd` |
| Wind | `#d2915d` (once `#dc8d48`) |
| Wood | `#74bc74` |
| Earth | `#d58a6c` |
| Thunder | `#6f75d4` |
| Light | `#cfb55d` |
| Dark | `#7d5bbc` (once `#6b4373`) |
| Neutral | `#83959d` |
| Numbers | `#4d92e7` |

- **Sigil links:** `<link=explain#N>`. The numbers mean 1 Wind, 2 Water, 3 Fire, 4 Earth, 5 Wood, 6 Ice, 7 Thunder, 8 Light, 9 Dark. Never renumber them.
- **Other highlight colors:**
  - Story highlights: `#fed196`. Tutorial highlights: `#3266b4`.
  - Item and facility names in system text: `<color=#ef903d>「X」</color>` → `<color=#ef903d>"X"</color>`.
  - Event hint: pink `#bd5576`.
  - Market news: tags around crop names in 「」 or 『』. Keep the tag order and change only the quote marks.

## 4. Formulas and English templates

### Skills and statuses

| Japanese | English |
|---|---|
| 攻撃力の{0}分の<color>地属性ダメージ</color>を与える | dealing <color>Earth DMG</color> equal to {0} of ATK |
| 最大で攻撃力の{0}分の… | up to <color>…DMG</color> equal to {0} of ATK |
| 「燃焼」：… (status defined after a break) | "Burn": … (quoted, capitalized term) |
| （効果時間：16秒、クールタイム：Y秒） | (Duration: 16s, Cooldown: Ys) |
| 最大Nスタック | max N stacks; combined as (max 10 stacks, Duration: 16s) |
| スタック不可 | does not stack |
| 星響スキルを発動した後 | After using a Star Echo Skill |
| ・小 / ・大 | (S) / (L): "Energy Recovery Amp Up (L)" |
| Ⅰ–Ⅲ, ・一 / 二 | Roman numerals: "Dark Offensive II", "Production Boost Facilities II". A ・3 suffix becomes ": 3" ("Fertile Soil Clearing: 3"). |
| Kibo skill names (ラズリンの尻尾なぎ払い) | Always the possessive: "Lazlin's Tail Sweep" (proposed) |
| 料理による防御力上昇13 | Dish DEF Up 13 |
| 同行者のステータスを12%継承 | Inherits 12% of the companion's stats |

Skills come in pairs: a short summary, then a detailed line with placeholders. Translate both with matching terms.

### Buffs and food

| Japanese | English |
|---|---|
| 使用後、チーム全体のXがN%増加する（300秒間）。 | After use, increases the whole team's X by N% (300 sec). |
| 〇〇を使用しました。チーム全員の攻撃力が90アップし、400秒間継続します。 | Used 〇〇. Increases the whole team's ATK by 90 for 400 sec. |

Buff and item text keeps the effect first, then a line break, then the flavor.

### Kibo goals

| Japanese | English |
|---|---|
| Xのアクティブスキルを{n}回発動する | Use X's active skill {n} times |
| Xのレベルを{n}にする | Raise X to Lv. {n} |
| Xの6種の潜在能力をすべてランクBにする | Raise all 6 of X's Potentials to Rank B |
| Xの絆レベルを{n}にする | Raise X's Bond Level to {n} |

### Events and checks

- Event intros end with a pink hint: `<color=#bd5576>（『テララ』との絆値が上昇する）</color>` → `<color=#bd5576>(Bond Points with "Terara" will rise)</color>`.
- Checks:
  - 【洞察】 → [Insight] (proposed)
  - 【勇気】 → [Courage] (proposed)
  - 【縁結び】 → [Matchmaking] (proposed)
  - 【法力】 → [Mana] (proposed)
- 判定, 試験 and 検定 all mean the same thing: write "check" ("test" or "exam" only where the scene calls it that).

### Voice-line categories (fixed)

| Japanese | English |
|---|---|
| 自己紹介 | Introduction |
| 詳細・1–3 | Details 1–3 |
| 自分について | About Self |
| 星臨者について | About the Starborn |
| 世界見聞 | World Insights |
| エピソード | Episode |
| 必殺技 | Ultimate |

These labels are proposed if the names list has no English for them.

### Tiers

**Quality tiers:**

| Japanese | English | Notes |
|---|---|---|
| 普通 | Plain | |
| 上質 | Fine | |
| 極上 | Superb | |
| 特上 | Superior | |
| 逸品 | Exquisite | Existing item names keep their established tier: "Choice Honey-Roasted Juicy Tomato" |
| 至高 | Supreme | |

**Trait and factor tiers:**

| Japanese | English |
|---|---|
| 普通 | Normal |
| 優良 | Good |
| 卓越 | Superior |

**Variant prefix and Star Blessing suffixes:**

- 輝く → "Shining" (not "Radiant" or "Gleaming").
- Star Blessing suffixes: ・蛍 Firefly, ・爍 Shuo, ・輝 Shine, ・耀 Radiant, ・煌 Brilliant.

## 5. Names

- **The existing English and the names list are the reference.** Use their forms exactly.
  - A name with no English is romanized and marked (proposed) in the lore book.
  - In translations, never invent a second form for a name that already has one.
- **Romanization:**
  - Japanese and fantasy katakana: follow the established spelling (Symphoria, Luruka, Cathbelle, Terara).
  - Unseen katakana names: use readable Hepburn.
  - Chinese-origin names: use pinyin: 小玉 Xiaoyu, 塗山小玉 Tushan Xiaoyu, 寒悠悠 Han Youyou, 蘭香子 Lan Xiangzi.
- **Translate descriptive names** for places, items and skills: 芽吹の谷 Sprout Valley, 終刻の風塁 Windfort of the Final Hour, 星降りの剣 Sword of Falling Stars.
- **Fixed terms:**
  - 星臨者 Starborn; ナイトフォール Vespervamp; メテオール Staray; ドゥル Duru.
  - 仙狐 Celestial Fox; 心眼 Mind's Eye.
  - 源脈 Source Vein ("Wellspring" only where an existing item already uses it); 星満の果実 Starfull Fruit.
  - 翼人 Wingfolk; 獣人 Beastfolk; 凶獣 Fiend; 進化教団 Evolution Cult.
  - キボ Kibo (singular and plural); 星脈 Star Vein; ロジニア連邦 Roginia Federation.
- **Names that vary in the existing English:**
  - Kibo descriptions sometimes use internal names. Write the official English: ロックフレイ → Fidoro, デモンマスク → Hell Oni Mask, ホタホタル → Pikarin, ウッディー → Woodda, フォーリー → Leafia, ネロアルバ → Xiaohei Xiaobai.
  - These pairs differ in the existing English: Ortamit/Otamit, Carabird/Karabird, Maegalum/Megalm, Heaviro/Heavyro, Waokky/Waokki, Meraleed/Melarid, Mefon/Meefon, Usugane-oni/Pale Gold Oni, Mofriine/Downybrinny, Reina/Lena, Sygna/Blue Cygna.
  - **The lore book's names section is the authority for the pairs.** Use its form every time. If it gives no form, do not choose one yourself; flag the line as unresolved.
- **Tuning names:** use the names-list form even where unlock-line pairs differ (千里の彼方に想い寄せ vs 想いを寄せる).