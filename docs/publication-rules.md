# Publication rules: captions, quota, quizzes, Shorts

Rules for publishing a film of a series (decided 2026-12-18 with the first four films of maths-5e-05). They belong to
this project, which sends and schedules: the `/publish-video` skill of creation-studio only points here.
Code that already enforces part of them: `tools/publish/captions.py` (only the video's language, fr and en go at
once; the other translations wait in `captions_queue.json` and a nightly timer sends them with the quota left; a
translation whose times differ from the base `.srt` is refused), `tools/publish/quota.py` (daily counter).
Enforced by code: `captions.py --replace`/`--all` (`-CaptionsOnly -Replace` of `publish_youtube.ps1`) is refused when the quota left cannot pay
for it (`--force` / `-Force` to override); `python tools/publish/quizcheck.py videos/<folder>...` checks a `quiz.md`;
`python tools/publish/shorts_plan.py --lang fr|en --first <day> --count 10 [--film <day>]` gives the dates of the Shorts.
The numbers (Shorts hours per channel, quiz limits, languages sent at once) are in `config/publication_rules.json`, read
by `tools/publish/rules.py`: change them there, never in the code.
**Do not force `--replace`/`--all`/`-CaptionsOnly -Replace` to send everything at once**: that skips the queue, and
it is what used up the quota on 2026-12-18 (8 replacements at 450 units).

## Captions

**Film Godot** : `tools/montage/lesson_shorts/godot_export.py <dossier vidéo>/<partie>/<langue> g002 <nom du dossier>` copie le film,
fabrique le `.srt` (départs de scène pris dans `video_godot.txt`, jamais en cumulant les durées : dérive de 0,2 à 0,3 s) et affiche les chapitres.
Traductions : une ligne par réplique du script, puis `tr_apply.py` découpe chaque ligne en autant de blocs que le `.srt` de base, **mêmes temps** (sinon l'API refuse :
« its times differ »). Vérifier les temps avant l'envoi, ne rien renvoyer ensuite pour un détail.

## YouTube quota

10 000 unités par jour (remise à 09h00 à Paris). Une piste ajoutée coûte 400, remplacée 450, miniature et mise à jour 50.
Le 18/12/2026, 4 films ont consommé 9 734 unités, dont 3 600 gaspillées en pistes renvoyées pour un décalage de 0,2 s.
- Valider les SRT avant tout envoi (mêmes numéros et temps que la base) ; **ne jamais renvoyer** une piste pour un décalage d'un dixième de seconde.
- Lire le compteur du jour avant chaque série (journal `stats/youtube_quota.jsonl` sur le serveur) et chiffrer la série.
- **Ordre** : les envois et programmations de Shorts d'abord (dates fixes), puis les sous-titres avec le reste. Les langues manquantes s'ajoutent le lendemain ou à la main dans Studio (0 unité) : ne pas retarder une sortie pour elles.

## Thumbnails

`tools/montage/lesson_shorts/thumbnail_card.py <film> <seconds> <out.jpg> --lang fr|en --subject MATHÉMATIQUES --title "CALCUL LITTÉRAL" --part "PARTIE 1" --grade 5e`
makes the 1280×720 card: a frame of the film (the class), the channel's emblem and name, the subject, the course name, the part
and the grade (French level `5e`; American grade `6th GRADE` on the English channel, the notion's Common Core level).
Look at it before sending. `thumbnails.set` costs 50 units.

## Quizzes (saisis par l'utilisateur dans YouTube Studio)

Je prépare, l'utilisateur saisit (l'API ne sait pas créer de quiz). Fichier `videos/<vidéo>/quiz.md`, un par vidéo et par langue, à écrire **pour chaque film**
(modèle : `videos/2026-12-13_edu-maths-5e-11/quiz.md`).
- **10 questions au plus**, 3 réponses, la bonne en gras ; **la place de la bonne réponse alterne** (jamais plus de 2 fois de suite à la même place, aucune place pour plus de la moitié des questions ; vérifié par `quizcheck.py`) ; tableau `| Placer à | Question | Réponses |`.
- Une question par notion, dans l'ordre du film, **posée après la réplique qui donne la réponse** (fin de la réplique + 0,5 s) ; au moins 10 s entre deux questions.
- Calculer le minutage **film par film** : le film anglais est plus court que le français. Source : les scènes et `life.json` du projet (`lcalc_shorts.lines(clé)`), jamais à l'oreille.
- Un « Commentaire à épingler » à la fin du fichier : le défi de clôture du film, dans sa langue.
- Pas de texte ni de nombre inventé : tout vient du script. Distracteurs = erreurs réellement commises dans le film (le piège de Gaspard).
- Puis l'envoyer à la page web : `scp videos/<vidéo>/quiz.md <VS_SERVER>:<VS_SERVER_DIR>/videos/<vidéo>/quiz.md` (ou `push_video.ps1`, qui le joint) ; la fiche l'affiche alors.

## Shorts de la leçon

Détail du standard (accroche, titre, boucle) : skill `creer-short`. En série pour un film :
- **5 Shorts par film et par chaîne** (un par notion ou piège), 17 à 24 s, 1080×1920 à 25 i/s, montés par ffmpeg depuis le film Godot (jamais de nouveau rendu) :
  `video-studio\tools\montage\lesson_shorts\lcalc_shorts.py` (modèle d'une série, 20 Shorts), puis `lcalc_folders.py` (dossiers de publication + `lcalc_schedule.tsv`).
- Dossier `videos/<date>_lc-<partie>-<langue>-<n>-<nom>/` : `publish.json` (privé, catégorie 27, `cover_time_ms` 1000) + `output/`. Description : phrase d'accroche, « La leçon complète : <lien> », hashtags (`#quiz`, pas `#Shorts`). `publish.json` porte `"kind": "short"` et `"related_to"` (dossier de la leçon complète).
- **Ne sortir un Short qu'une fois sa leçon programmée ou en ligne.** Quatre Shorts différents par partie : jamais le même copié d'une chaîne à l'autre, chaque chaîne a son titre.
- **Rythme** (décidé le 2026-12-18) : un Short par jour et par chaîne, à partir du lendemain de la leçon. Chaîne française : week-end 12h, semaine 17h. Chaîne anglaise : équivalent côte est des États-Unis, en hiver 18h Paris le week-end (12h ET) et 22h Paris en semaine (16h ET) ; recalculer à l'heure d'été. Jamais sur l'heure d'un film long.
- Titres et descriptions : **validés par l'utilisateur avant tout envoi** (tableau de tous les titres). Titre de langue de la chaîne, tension vraie, niveau US (« 6th Grade ») dans le titre anglais du film long, pas du Short.
- Envoi : `publish_youtube.ps1` puis `schedule_youtube.ps1 -At "<AAAA-MM-JJ>T<hh:mm>"` pour chacun (l'erreur finale « No subtitles » est normale pour un Short) ; coût ≈ 100 unités de quota par Short (miniature + mise à jour).
- « Vidéo similaire » (Short → leçon) : à la main dans Studio ; l'onglet « Vidéos similaires » de video-studio liste ceux à relier.
- Contrôler 1 image 0 et la dernière de chaque Short (figure et défi visibles dès l'image 0, boucle identique) ; regarder des extraits, jamais « envoyé sans avoir vu ».

## Miniature d'une vidéo déjà en ligne

`powershell -ExecutionPolicy Bypass -File tools\deploy\thumbnail_youtube.ps1 videos\<dossier> [videos\<dossier> ...] [-DryRun] [-Force]`
applique le fichier `thumbnail` de `publish.json` (dossier du serveur : `push_video.ps1` l'y envoie) avec `thumbnails.set`,
50 unités chacune. Le moteur n'applique une miniature qu'à l'envoi : pour une vidéo déjà en ligne, c'est cette commande.
La somme de l'image envoyée est gardée dans `thumbnails.json` à côté de `published.json` : la même image n'est jamais
renvoyée. Le coût total est compté avant tout envoi ; quota insuffisant = rien n'est envoyé, sauf `-Force`.
