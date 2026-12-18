"use strict";
// English / French switch. The code writes English; in French, every text the page creates goes through
// translate(): the page's own words and the sentences sent by the server (states, verdicts, advice).
// A key with {0}, {1}… matches a sentence with figures or names in it. What people wrote (comments,
// descriptions, captions) is passed as raw() and never translated. An unknown text stays in English.

const LANG = (() => {
  let chosen = null;
  try { chosen = localStorage.getItem("vs-lang"); } catch { /* private window */ }
  return chosen || (navigator.language?.toLowerCase().startsWith("fr") ? "fr" : "en");
})();
const LOCALE = LANG === "fr" ? "fr-FR" : "en-GB";
const raw = (text) => document.createTextNode(String(text ?? ""));

const FRENCH = {
  // header, tabs, filters
  "Refresh": "Actualiser", "Loading…": "Chargement…", "Videos": "Vidéos", "To answer": "À répondre", "Next video": "Prochaine vidéo",
  "Planning": "Planning", "Reload": "Recharger", "A new version of this page is available.": "Une nouvelle version de cette page est disponible.",
  "YouTube quota used up": "Quota YouTube épuisé", "back at": "retour à", "YouTube units left": "unités YouTube disponibles", "reset at": "remise à zéro à",
  "units used today": "unités utilisées aujourd'hui", "The day starts at midnight Pacific time; the counter is back at": "La journée commence à minuit (heure du Pacifique) ; le compteur repart à",
  "Estimate: only the calls of this project are counted.": "Estimation : seuls les appels de ce projet sont comptés.",
  "views": "vues", "likes": "j'aime", "Shorts under their lesson": "Shorts sous leur leçon", "(Shorts together)": "(Shorts cumulés)", "{0} Shorts": "{0} Shorts",
  "{0} lessons or videos": "{0} leçons ou vidéos", "{0} Shorts folded": "{0} Shorts repliés", "Invalid expression (ignored): {0}": "Expression invalide (ignorée) : {0}", "Comm. {0}": "Comm. {0}",
  "Overview": "Aperçu", "Lesson": "Leçon", "Short": "Short",
  "Actions": "Actions", "Comments": "Commentaires", "Open on": "Ouvrir sur",
  "Room for other applications: one entry, one address.": "Place pour d'autres applications : une entrée, une adresse.",
  "units available": "unités disponibles", "reset": "reset", "starts again in": "repart dans", "YouTube quota of the day (estimated by video-studio)": "Quota YouTube du jour (estimé par video-studio)",
  "Video uploads (separate counter)": "Envois de vidéos (compteur séparé)", "Reading the videos": "Lecture des vidéos", "Changing titles, texts and times": "Changement des titres, textes et horaires",
  "Reading the comments": "Lecture des commentaires", "Answering comments": "Réponses aux commentaires", "Reading the channels": "Lecture des chaînes", "Sending subtitles": "Envoi des sous-titres",
  "Reading the subtitles": "Lecture des sous-titres", "Thumbnails": "Vignettes", "Reading the playlists": "Lecture des playlists", "Searching": "Recherches",
  "Next releases": "Prochaines sorties", "Open the planning": "Ouvrir le planning", "Nothing scheduled.": "Rien de programmé.", "Comments": "Commentaires", "Comments to answer": "Commentaires à traiter",
  "Video": "Vidéo", "Comm.": "Comm.", "Clear the filters": "Effacer les filtres", "See the details": "Voir le détail", "Total of the Shorts of this lesson": "Total des Shorts de cette leçon", "Shorts": "Shorts",
  "Section": "Section", "Close": "Fermer", "Preview full screen": "Aperçu en plein écran", "Nothing to play": "Rien à lire", "Watched on average": "Regardé en moyenne", "Still there at the end": "Encore là à la fin",
  "Views per day since release": "Vues par jour depuis la sortie", "Scheduled: no figures yet.": "Programmée : pas encore de chiffres.", "The curve needs a few days of figures.": "La courbe demande quelques jours de chiffres.",
  "Open the statistics page": "Ouvrir la page de statistiques", "Only YouTube videos are edited here.": "Seules les vidéos YouTube se modifient ici.", "Description and hashtags": "Description et hashtags",
  "Save": "Enregistrer", "Cancel": "Annuler", "Subtitles, thumbnail and TikTok text are also set in the video info.": "Les sous-titres, la vignette et le texte TikTok se règlent aussi dans la fiche vidéo.",
  "Shorts online": "Shorts en ligne", "Short online": "Short en ligne", "scheduled": "programmé", "scheduled (plural)": "programmés", "private or draft": "privé ou brouillon", "private or draft (plural)": "privés ou brouillons",
  "Release": "Publication", "Not scheduled yet": "Pas de date",
  "Table": "Tableau", "Cards": "Cartes", "Display": "Affichage", "Title": "Titre", "Channel": "Chaîne", "State": "État", "Date": "Date", "Views": "Vues", "Likes": "J'aime", "Comments": "Commentaires",
  "contains": "contient", "does not contain": "ne contient pas", "is equal to": "est égal à", "is different from": "est différent de", "starts with": "commence par", "ends with": "finit par",
  "regular expression": "expression régulière", "is empty": "est vide", "is not empty": "n'est pas vide", "greater than": "supérieur à", "greater than or equal to": "supérieur ou égal à",
  "less than": "inférieur à", "less than or equal to": "inférieur ou égal à", "equal to": "égal à", "different from": "différent de", "between (included)": "entre (inclus)",
  "after": "après le", "before": "avant le", "on": "le", "between": "entre le", "and": "et", "AND": "ET", "OR": "OU", "(none)": "(aucun)", "none": "aucun",
  "Operator": "Opérateur", "Value": "Valeur", "Second value": "Seconde valeur", "and…": "et…", "Condition": "Condition", "Second condition": "Seconde condition", "Remove": "Retirer", "+ Add a condition": "+ Ajouter une condition",
  "Match the case": "Respecter la casse", "Valid expression": "Expression valide", "Search a value": "Chercher une valeur", "Select all": "Tout sélectionner", "None": "Aucun", "Clear": "Effacer", "OK": "OK",
  "Smallest first": "Plus petit d'abord", "Largest first": "Plus grand d'abord", "Oldest first": "Plus ancien d'abord", "Newest first": "Plus récent d'abord", "A → Z": "A → Z", "Z → A": "Z → A",
  "Clear the column filters": "Effacer les filtres de colonnes", "Remove the filter": "Retirer le filtre", "Fold the Shorts": "Replier les Shorts", "Unfold the Shorts": "Déplier les Shorts",
  "Selected video": "Vidéo sélectionnée", "Click a line to see the video, its figures and its comments here.": "Cliquez une ligne pour voir ici la vidéo, ses chiffres et ses commentaires.",
  "Preview": "Aperçu", "Stats": "Stats", "Edit": "Modifier", "Full screen": "Plein écran", "Open on YouTube": "Ouvrir sur YouTube", "Open on TikTok": "Ouvrir sur TikTok", "Server file": "Fichier du serveur",
  "Full stats": "Stats complètes", "Read and answer": "Lire et répondre", "Read": "Lire", "Edit on YouTube": "Modifier sur YouTube", "Shorts together": "Shorts cumulés",
  "No figures yet: the video is not published.": "Pas encore de chiffres : la vidéo n'est pas publiée.", "No comments: the video is not published.": "Pas de commentaires : la vidéo n'est pas publiée.",
  "Search title, folder, hashtag": "Chercher titre, dossier, hashtag", "Search videos": "Chercher des vidéos", "Filters": "Filtres", "Filters ({0})": "Filtres ({0})",
  "Status": "État", "All": "Tous", "Upcoming": "À venir", "TikTok draft to post": "Brouillon TikTok à publier", "Public": "Publique",
  "Private or unlisted": "Privée ou non répertoriée", "Platform": "Plateforme", "Channel": "Chaîne", "Format": "Format", "Shorts": "Shorts", "Long videos": "Vidéos longues", "Sort by": "Trier par", "Newest": "Plus récentes",
  "24 h progression": "Progression sur 24 h", "Views": "Vues", "Engagement rate": "Taux d'engagement", "Watched on average (YouTube)": "Regardé en moyenne (YouTube)",
  "Comments to answer": "Commentaires à traiter", "To answer only": "À répondre seulement", "Reset": "Réinitialiser", "Reset filters": "Réinitialiser les filtres",
  "Close": "Fermer", "{0} video(s)": "{0} vidéo(s)", "{0} of {1}": "{0} sur {1}", "No video matches these filters.": "Aucune vidéo ne correspond à ces filtres.",
  "No video yet.": "Aucune vidéo pour l'instant.", "Counters of {0}": "Compteurs du {0}", "No collection yet": "Aucun relevé pour l'instant",
  "Counters refreshed.": "Compteurs actualisés.", "Session expired.": "Session expirée.",
  "Your session has expired. Sign in again? Unsent replies will be lost.": "La session a expiré. Se reconnecter ? Les réponses non envoyées seront perdues.",
  "video-studio {0}": "video-studio {0}", "unknown version": "version inconnue", "build {0} of {1}": "build {0} du {1}", "build {0}": "build {0}",
  "no build information": "pas d'information de build", "running in Docker": "dans Docker", "running in plain Python (no container)": "en Python (sans conteneur)",
  "started {0}": "démarré le {0}",
  // channels
  "Channels": "Chaînes", "Channels: none": "Chaînes : aucune", "Channels: {0}": "Chaînes : {0}", "Channels shown": "Chaînes affichées", "{0} ticked": "{0} cochée(s)",
  "read only": "lecture seule", "You can look, not change": "Consultation seule", "No channel ticked: open the list to tick some.": "Aucune chaîne cochée : ouvre la liste pour en cocher.",
  "No channel ticked: open the Channels list.": "Aucune chaîne cochée : ouvre la liste Chaînes.", "{0} account \"{1}\" is not available.": "Le compte {0} « {1} » n'est pas disponible.",
  // tiles
  "Remove from the list": "Retirer de la liste", "Publish again": "Republier", "Deleted": "Supprimée", "removed from YouTube": "retirée de YouTube",
  "Show the videos deleted on YouTube": "Afficher les vidéos supprimées sur YouTube", "Show the deleted": "Afficher les supprimées", "Hide the deleted": "Masquer les supprimées",
  "Remove \"{0}\" from the list? It is already gone from YouTube: it leaves this list and is not sent again.": "Retirer « {0} » de la liste ? Elle n'existe déjà plus sur YouTube : elle quitte cette liste et n'est pas renvoyée.",
  "Send \"{0}\" to YouTube again? The server publishes it at its planned date.": "Renvoyer « {0} » sur YouTube ? Le serveur la publie à sa date prévue.",
  "Removed from the list.": "Retirée de la liste.", "Back in the queue: the server will publish it.": "Remise dans la file : le serveur la publiera.",
  "The video is still on YouTube: delete it there first.": "La vidéo est toujours sur YouTube : supprime-la d'abord là-bas.",
  "This video was never sent to this channel.": "Cette vidéo n'a jamais été envoyée sur cette chaîne.",
  "YouTube could not be read: try again when the figures are back.": "YouTube n'a pas pu être lu : réessaie quand les chiffres seront revenus.",
  "Uploaded a few minutes ago: YouTube may not list it yet.": "Envoyée il y a quelques minutes : YouTube ne la liste peut-être pas encore.",
  "Subscribers": "Abonnés", "Followers": "Abonnés", "{0} video(s) · {1} likes": "{0} vidéo(s) · {1} j'aime", "{0} public video(s)": "{0} vidéo(s) publique(s)",
  "following {0}": "{0} abonnements", "{0} likes": "{0} j'aime", "in 24 h": "en 24 h", "{0} in 24 h": "{0} en 24 h", "out of {0} collected": "sur {0} relevés",
  "authorization to renew": "autorisation à renouveler", "authorization OK": "autorisation OK", "Not available.": "Non disponible.", "No data yet.": "Pas encore de données.",
  "Gained and lost": "Gagnés et perdus", "Day": "Jour", "Gained": "Gagnés", "Lost": "Perdus", "No change recorded yet.": "Aucun changement relevé pour l'instant.",
  "Videos that brought subscribers": "Vidéos qui ont apporté des abonnés", "Video": "Vidéo", "None from a video's watch page.": "Aucun depuis la page d'une vidéo.",
  "Who": "Qui", "YouTube only names the subscribers whose subscriptions are public: none of yours.": "YouTube ne nomme que les abonnés dont les abonnements sont publics : aucun des tiens.",
  "Who watches": "Qui regarde", "YouTube channel {0}": "Chaîne YouTube {0}", "TikTok account": "Compte TikTok", "Age and gender of viewers": "Âge et sexe des spectateurs",
  "Countries, in views": "Pays, en vues", "YouTube Analytics, data up to {0}.": "YouTube Analytics, données jusqu'au {0}.", "YouTube Analytics has no data yet.": "YouTube Analytics n'a pas encore de données.",
  "Age and gender not available.": "Âge et sexe non disponibles.", "Not enough viewers yet for YouTube to give ages and genders.": "Pas encore assez de spectateurs pour que YouTube donne l'âge et le sexe.",
  "Men": "Hommes", "Women": "Femmes", "Other": "Autre", "Likes in total": "J'aime au total", "Public videos": "Vidéos publiques", "no change in 24 h": "aucun changement en 24 h",
  "Followers since {0}": "Abonnés depuis le {0}", "TikTok's API gives numbers only: no names, ages or countries. See TikTok Studio in the app.": "L'API TikTok ne donne que des nombres : ni noms, ni âges, ni pays. Voir TikTok Studio dans l'application.",
  // video cards
  "Copy video link": "Copier le lien de la vidéo", "Copy the {0} video link": "Copier le lien de la vidéo {0}", "{0} video link copied.": "Lien de la vidéo {0} copié.",
  "{0} video link copied. The video is private: only you can open it.": "Lien de la vidéo {0} copié. La vidéo est privée : toi seul peux l'ouvrir.",
  "Figures of the {0} video": "Chiffres de la vidéo {0}", "{0} views": "{0} vues", "{0} shares": "{0} partages", "(old values)": "(anciennes valeurs)",
  "Comments ({0})": "Commentaires ({0})", "{0} to answer": "{0} à traiter", "Stats": "Stats", "Edit": "Modifier", "Open": "Ouvrir",
  "Video info": "Fiche vidéo", "Info": "Fiche", "Copy TikTok caption": "Copier la légende TikTok", "Copy caption": "Copier la légende", "no project folder": "sans dossier de projet",
  "Play {0}": "Lire {0}", "Quiz · {0}": "Quiz · {0}", "Subtitles": "Sous-titres", "French": "français", "English": "anglais", "German": "allemand", "Spanish": "espagnol", "Chinese": "chinois", "Hindi": "hindi",
  "{0} subtitles": "Sous-titres {0}", "{0} views in 24 h": "{0} vues en 24 h", "engagement {0} %": "engagement {0} %", "{0} % watched on average": "{0} % regardé en moyenne",
  "watched on average": "regardé en moyenne", "still there at the end": "encore là à la fin", "views trend": "évolution des vues",
  // states (server)
  "Scheduled": "Programmée", "Unlisted": "Non répertoriée", "Private": "Privée", "Unknown visibility": "Visibilité inconnue", "Not found": "Introuvable",
  "Published": "Publiée", "Draft sent": "Brouillon envoyé", "Friends": "Amis", "Followers only": "Abonnés seulement", "Only me": "Moi uniquement",
  "Not published": "Non publiée", "Local": "Local", "Local · due": "Local · imminente", "Local · planned": "Local · planifiée", "Local (not on YouTube yet)": "Local (pas encore sur YouTube)", "Gave up": "Abandon", "link only": "lien seulement", "private until {0}": "privée jusqu'au {0}",
  "YouTube could not be read": "YouTube n'a pas pu être lu", "deleted, or not listed yet": "supprimée, ou pas encore listée", "by hand, not matched on the channel": "à la main, introuvable sur la chaîne",
  "not public: finish in the TikTok app": "pas publique : à terminer dans l'application TikTok", "TikTok could not be read": "TikTok n'a pas pu être lu",
  "as sent; not in the public list": "telle qu'envoyée ; absente de la liste publique", "not in the public list": "absente de la liste publique", "visibility not tracked": "visibilité non suivie",
  "no schedule, {0}": "sans date, {0}", "invalid schedule date": "date de planification invalide", "{0} failed attempts: change the schedule to try again": "{0} essais ratés : change la date pour réessayer",
  "the server publishes within 5 min, {0}": "le serveur publie d'ici 5 min, {0}", "will be public": "sera publique", "will be private": "sera privée", "will be unlisted": "sera non répertoriée",
  "will arrive as a draft": "arrivera en brouillon", "will be only me": "sera visible par moi uniquement", "will be friends": "sera visible par les amis", "will be followers": "sera visible par les abonnés",
  "YouTube unavailable: {0}": "YouTube indisponible : {0}",
  // player
  "Server file": "Fichier serveur", "File": "Fichier", "Open on {0}": "Ouvrir sur {0}", "The browser cannot play this file.": "Le navigateur ne peut pas lire ce fichier.",
  "Nothing to play: no public video on a platform and no file on the server.": "Rien à lire : aucune vidéo publique et aucun fichier sur le serveur.",
  "TikTok does not play this video here: use “Open on TikTok” or “Server file”.": "TikTok ne lit pas cette vidéo ici : utilise « Ouvrir sur TikTok » ou « Fichier serveur ».",
  // comments
  "Comments — {0}": "Commentaires — {0}", "{0} like(s)": "{0} j'aime", "edited": "modifié", "Public reply…": "Réponse publique…", "Reply publicly": "Répondre publiquement",
  "Type a reply first.": "Écris d'abord une réponse.", "Reply posted.": "Réponse publiée.", "Save": "Enregistrer", "Cancel": "Annuler", "Comment updated.": "Commentaire modifié.",
  "Delete your comment permanently?\n\n{0}": "Supprimer définitivement ton commentaire ?\n\n{0}", "Comment deleted.": "Commentaire supprimé.", "Delete": "Supprimer", "Reply": "Répondre",
  "Replies are closed on this thread.": "Les réponses sont fermées sur ce fil.", "answered": "répondu", "to answer": "à répondre", "{0} thread(s), read at {1}": "{0} fil(s), lus à {1}",
  "Open on YouTube": "Ouvrir sur YouTube", "No comment on this video.": "Aucun commentaire sur cette vidéo.", "Only the 1000 latest threads are shown.": "Seuls les 1000 fils les plus récents sont affichés.",
  "See the whole thread": "Voir tout le fil", "No comment waiting for an answer.": "Aucun commentaire en attente.",
  "TikTok comments are not listed: the TikTok API does not give access to them.": "Les commentaires TikTok ne sont pas listés : l'API TikTok n'y donne pas accès.",
  "TikTok comments": "Commentaires TikTok", "This video has {0} comment(s). TikTok's public API gives their number only: they cannot be listed or answered from here.": "Cette vidéo a {0} commentaire(s). L'API publique de TikTok n'en donne que le nombre : impossible de les lire ou d'y répondre d'ici.",
  "Open the video on TikTok": "Ouvrir la vidéo sur TikTok", "Open the TikTok app to read them.": "Ouvre l'application TikTok pour les lire.",
  // edits
  "Title": "Titre", "Description": "Description", "Visibility": "Visibilité", "Unlisted (link only)": "Non répertoriée (lien seulement)", "Save on YouTube": "Enregistrer sur YouTube",
  "Scheduled release on {0}: changing the visibility cancels it.": "Publication programmée le {0} : changer la visibilité l'annule.",
  "Change the visibility from \"{0}\" to \"{1}\" on YouTube?": "Passer la visibilité de « {0} » à « {1} » sur YouTube ?", "Saved on YouTube.": "Enregistré sur YouTube.",
  "Edit the YouTube video": "Modifier la vidéo YouTube", "Publication time": "Date de publication", "Server time ({0}). Empty: nothing is published automatically.": "Heure du serveur ({0}). Vide : rien n'est publié automatiquement.",
  "YouTube visibility": "Visibilité YouTube", "YouTube description": "Description YouTube", "Caption (TikTok)": "Légende (TikTok)", "Hashtags": "Hashtags", "Separated by spaces.": "Séparés par des espaces.",
  "Already published on {0}: these changes do not modify what is online there.": "Déjà publiée sur {0} : ces changements ne modifient pas ce qui y est en ligne.",
  "Saved on the server.": "Enregistré sur le serveur.", "Planned publication — {0}": "Publication prévue — {0}", "Continue?": "Continuer ?", "Video info — {0}": "Fiche vidéo — {0}",
  "Tags": "Tags", "Caption": "Légende", "Copy": "Copier", "Text only": "Texte seul", "Hashtags only": "Hashtags seuls", "{0} copied.": "{0} : copié.", "Text": "Texte", "Comment": "Commentaire",
  "TikTok caption": "Légende TikTok", "Instagram caption": "Légende Instagram", "Answer": "Réponse", "Question {0}": "Question {0}", "Question {0} · {1}": "Question {0} · {1}", "Comment to pin": "Commentaire à épingler",
  "Copy duration": "Copier la durée", "Duration": "Durée",
  "Related videos": "Vidéos liées", "Similar video": "Vidéo similaire", "Copy Studio link": "Copier le lien Studio", "Studio link": "Lien Studio", "Lesson:": "Leçon :", "Lesson title": "Titre de la leçon", "Copy lesson title": "Copier le titre de la leçon",
  "Open in Studio": "Ouvrir dans Studio", "Done": "Fait", "Show done": "Montrer ceux faits", "No Short left to link.": "Plus aucun Short à relier.",
  "The lesson is not public yet: YouTube may not offer it.": "La leçon n'est pas encore publique : YouTube peut ne pas la proposer.",
  "This browser cannot keep the tick.": "Ce navigateur ne peut pas garder la coche.",
  "In YouTube Studio, open the Short, choose the lesson in \"Related video\" and save, then tick it here. The YouTube API cannot do it.": "Dans YouTube Studio, ouvre le Short, choisis la leçon dans « Vidéo similaire » et enregistre, puis coche-le ici. L'API YouTube ne permet pas de le faire.",
  "{0} left out: 5 hashtags at most.": "{0} écartés : 5 hashtags au maximum.", "On YouTube but not here: {0}": "Sur YouTube mais pas ici : {0}", "Show what differs from YouTube": "Montrer ce qui diffère de YouTube",
  "Reference": "Référence", "≠ Text and hashtags": "≠ Texte et hashtags", "≠ Text differs": "≠ Texte différent", "≠ Hashtags differ": "≠ Hashtags différents", "= Same as YouTube": "= Identique à YouTube",
  "Download": "Télécharger", "Thumbnail": "Miniature", "Copy image": "Copier l'image", "Sent to YouTube at publication": "Envoyée à YouTube à la publication", "On YouTube now": "Sur YouTube maintenant", "Image copied.": "Image copiée.", "Could not copy the image: use Download.": "Impossible de copier l'image : utilise Télécharger.", "{0} questions": "{0} questions", "{0} languages": "{0} langues", "Platforms": "Plateformes", "Edit fields": "Modifier les champs", "View or edit the JSON": "Voir ou modifier le JSON",
  "Save publish.json": "Enregistrer publish.json", "Back": "Retour", "Already published: changing this file does not modify what is online.": "Déjà publiée : modifier ce fichier ne change pas ce qui est en ligne.",
  "published.json (publication log, read only)": "published.json (journal de publication, lecture seule)",
  // statistics
  "views per hour": "vues par heure", "{0} h ago": "il y a {0} h", "now": "maintenant", "{0} h ago: +{1} views": "il y a {0} h : +{1} vues", "Views per hour, last 24 h": "Vues par heure, dernières 24 h",
  "Hook": "Accroche", "Retention": "Rétention", "Spread": "Diffusion", "Still watching at 3 s": "Encore là à 3 s", "Still watching at 2 s": "Encore là à 2 s", "Stayed to watch": "Restés regarder",
  "Watched on average": "Regardé en moyenne", "At the end": "À la fin", "Watched in full": "Regardée en entier", "Shares per 1,000 views": "Partages pour 1 000 vues",
  "Saves /1,000": "Enregistrements /1 000", "Favourites /1,000": "Favoris /1 000", "Comments /1,000": "Commentaires /1 000", "Likes /1,000": "J'aime /1 000", "Likes /1,000 ({0})": "J'aime /1 000 ({0})",
  "Average watch time (s)": "Durée moyenne regardée (s)", "Watched in full (%)": "Regardée en entier (%)", "Still there at 2 s (%)": "Encore là à 2 s (%)", "Favourites (count)": "Favoris (nombre)",
  "too early": "trop tôt", "Strong": "Fort", "Typical": "Habituel", "Average": "Moyen", "Weak": "Faible", "▲ Strong": "▲ Fort", "= Typical": "= Habituel", "= Average": "= Moyen", "▼ Weak": "▼ Faible",
  "Your median {0} (mark)": "Ta médiane {0} (repère)", "Default thresholds: good from {0}, weak under {1}": "Seuils par défaut : bon à partir de {0}, faible sous {1}",
  "Waiting for YouTube Analytics (usually 2 to 3 days behind).": "En attente de YouTube Analytics (souvent 2 à 3 jours de retard).",
  "TikTok's API does not give this figure. Copy it from TikTok Studio.": "L'API TikTok ne donne pas ce chiffre. Recopie-le depuis TikTok Studio.",
  "No retention curve yet: YouTube needs more views or more time.": "Pas encore de courbe de rétention : YouTube a besoin de plus de vues ou de temps.",
  "Above typical": "Au-dessus de la normale", "Below typical": "Sous la normale", "Watch time": "Temps de visionnage", "Engaged views": "Vues engagées", "Against similar lengths": "Face aux durées proches",
  "not entered": "non saisi", "Subscribers gained": "Abonnés gagnés", "{0} share(s)": "{0} partage(s)", "{0} s of {1} s": "{0} s sur {1} s",
  "Figures from {0} Studio": "Chiffres de {0} Studio", "Every field is optional; empty it to remove the figure. Kept on the server with today's date and view count.": "Chaque champ est facultatif ; vide-le pour retirer le chiffre. Conservé sur le serveur avec la date et les vues du jour.",
  "Edit {0} Studio figures": "Modifier les chiffres {0} Studio", "Add {0} Studio figures": "Ajouter les chiffres {0} Studio", "audience retention": "rétention de l'audience",
  "start": "début", "end": "fin", "Touch or hover the curve to read it. Above the dashed 100 % line: replays.": "Touche ou survole la courbe pour la lire. Au-dessus de la ligne pointillée des 100 % : relectures.",
  "At {0}: {1}": "À {0} : {1}", "Views at 24 h: not recorded": "Vues à 24 h : non relevées", "{0} views at 24 h": "{0} vues à 24 h", "{0} views at 24 h (median {1})": "{0} vues à 24 h (médiane {1})",
  "Loading the curve, the sources and the audience…": "Chargement de la courbe, des sources et de l'audience…", "mostly {0}": "surtout {0}", "no data yet": "pas encore de données",
  "Audience retention": "Rétention de l'audience", "Biggest drop: {0}–{1} s (segment “{2}”), −{3} pts": "Plus forte chute : {0}–{1} s (segment « {2} »), −{3} pts", "Biggest drop: {0}–{1} s, −{2} pts": "Plus forte chute : {0}–{1} s, −{2} pts",
  "Reach": "Portée", "Audience": "Audience", "Where views come from": "D'où viennent les vues", "Sources arrive with YouTube Analytics, 2 to 3 days after publication.": "Les sources arrivent avec YouTube Analytics, 2 à 3 jours après la publication.",
  "No source data yet.": "Pas encore de données sur les sources.", "Views over time": "Vues dans le temps", "Not enough collections for a trend yet.": "Pas encore assez de relevés pour une tendance.",
  "TikTok's API gives no sources, countries, ages or genders: see TikTok Studio.": "L'API TikTok ne donne ni sources, ni pays, ni âges, ni sexes : voir TikTok Studio.",
  "Shorts feed": "Flux Shorts", "YouTube search": "Recherche YouTube", "Home and subscriptions": "Accueil et abonnements", "Channel page": "Page de la chaîne", "External sites": "Sites externes", "Suggested videos": "Vidéos suggérées",
  "Direct or unknown": "Direct ou inconnu", "Playlists": "Playlists", "Other YouTube pages": "Autres pages YouTube", "Notifications": "Notifications", "Hashtag pages": "Pages de hashtag",
  "{0} days ago": "il y a {0} jours", "published {0}": "publiée le {0}", "waiting": "en attente", "no data": "pas de données", "stayed": "restés", "average": "moyenne", "at 3 s": "à 3 s", "at 2 s": "à 2 s", "shares /1,000": "partages /1 000",
  "Full stats": "Toutes les stats", "Not enough data yet.": "Pas encore assez de données.", "Keep": "Garder", "Adjust": "Ajuster", "Change": "Changer", "Best:": "Meilleure :", "Weakest:": "Plus faible :",
  "median, {0}": "médiane, {0}", "Lessons for the next video": "Leçons pour la prochaine vidéo", "Copy for creation": "Copier pour la création", "Lessons": "Leçons", "No video collected yet.": "Aucune vidéo relevée pour l'instant.",
  "{0} video(s) with a verdict": "{0} vidéo(s) avec un verdict", "{0} video(s) with a verdict, {1} waiting": "{0} vidéo(s) avec un verdict, {1} en attente",
  "Priority: hook": "Priorité : accroche", "Priority: retention": "Priorité : rétention", "Priority: spread": "Priorité : diffusion", "Biggest drop": "Plus forte chute", "Advice": "Conseil", "segment “{0}”": "segment « {0} »",
  "No verdict yet: a video needs enough views.": "Pas encore de verdict : une vidéo doit avoir assez de vues.", "No verdict yet: a video needs enough views and its YouTube Analytics figures.": "Pas encore de verdict : il faut assez de vues et les chiffres YouTube Analytics.",
  "Not judged yet:": "Pas encore jugées :", "With few videos, these are leads to test, not proven rules.": "Avec peu de vidéos, ce sont des pistes à essayer, pas des règles prouvées.",
  "Compared with the median of your {0} other {1} videos of at least {2} views. ▲ 10 % or more above it · = within 10 % · ▼ 10 % or more below.": "Comparé à la médiane de tes {0} autres vidéos {1} d'au moins {2} vues. ▲ 10 % ou plus au-dessus · = à 10 % près · ▼ 10 % ou plus en dessous.",
  "Default thresholds until {0} other {1} videos have {2} views ({3} so far). ▲ good · = average · ▼ weak.": "Seuils par défaut tant que {0} autres vidéos {1} n'ont pas {2} vues ({3} pour l'instant). ▲ bon · = moyen · ▼ faible.",
  "Views, comments and likes are the live counters of the YouTube API, which can trail YouTube Studio on a new video.": "Vues, commentaires et j'aime sont les compteurs en direct de l'API YouTube, qui peuvent retarder sur YouTube Studio pour une vidéo récente.",
  "Ratios use the {0} views of YouTube Analytics, a few days behind the live counter.": "Les ratios utilisent les {0} vues de YouTube Analytics, en retard de quelques jours sur le compteur.",
  "Ratios use the {0} views of YouTube Analytics, a few days behind the live counter (data up to {1}).": "Les ratios utilisent les {0} vues de YouTube Analytics, en retard de quelques jours (données jusqu'au {1}).",
  // verdicts and advice (server, tools/stats/diagnose.py)
  "strong hook": "accroche forte", "holds attention": "retient l'attention", "spreads well": "se diffuse bien", "weak hook": "accroche faible", "viewers leave early": "les spectateurs partent tôt", "few shares": "peu de partages",
  "Strong hook": "Accroche forte", "Holds attention": "Retient l'attention", "Spreads well": "Se diffuse bien", "Weak hook": "Accroche faible", "Viewers leave early": "Les spectateurs partent tôt", "Few shares": "Peu de partages",
  "Close to your usual": "Proche de ton habitude", "No verdict yet": "Pas encore de verdict", "Waiting for YouTube Analytics": "En attente de YouTube Analytics", "Not enough views yet": "Pas encore assez de vues",
  "Start on the strongest action": "Commence par l'action la plus forte", "Cut the slow part": "Coupe la partie lente", "Give viewers a reason to send it to a friend": "Donne une raison de l'envoyer à un ami",
  "Before editing, choose the first image: the strongest action, readable at once.": "Avant le montage, choisis la première image : l'action la plus forte, lisible tout de suite.",
  "Before editing, remove every second that does not move the story forward.": "Avant le montage, retire chaque seconde qui ne fait pas avancer l'histoire.",
  "Before editing, decide which moment a viewer would want to show someone.": "Avant le montage, décide quel moment un spectateur aurait envie de montrer.",
  "Keep opening this way.": "Continue d'ouvrir ainsi.", "Compare the first seconds of the best video and of the weakest.": "Compare les premières secondes de la meilleure vidéo et de la plus faible.",
  "Open on the strongest action, with no set-up before it.": "Ouvre sur l'action la plus forte, sans mise en place avant.", "Keep this pace.": "Garde ce rythme.", "Cut what slows the middle down.": "Coupe ce qui ralentit le milieu.",
  "Shorten the video and bring the pay-off sooner.": "Raccourcis la vidéo et avance la chute.", "Keep ending on a moment worth sending.": "Continue de finir sur un moment qu'on a envie d'envoyer.",
  "Compare the ending of the best video with the weakest.": "Compare la fin de la meilleure vidéo avec la plus faible.", "Give viewers a reason to send it to a friend.": "Donne une raison de l'envoyer à un ami.",
  "The biggest drops start around {0} s.": "Les plus fortes chutes commencent vers {0} s.",
  "Watch figures usually arrive 2 to 3 days after publication.": "Les chiffres de visionnage arrivent en général 2 à 3 jours après la publication.", "A verdict needs at least {0} views.": "Un verdict demande au moins {0} vues.",
  "The watch figures are not available.": "Les chiffres de visionnage ne sont pas disponibles.", "Add the TikTok Studio figures to judge the hook and the retention.": "Ajoute les chiffres TikTok Studio pour juger l'accroche et la rétention.",
  "{0} are still watching at 3 s.": "{0} regardent encore à 3 s.", "{0} are still watching at 3 s against a median of {1}.": "{0} regardent encore à 3 s, contre une médiane de {1}.",
  "{0} are still watching at 2 s.": "{0} regardent encore à 2 s.", "{0} are still watching at 2 s against a median of {1}.": "{0} regardent encore à 2 s, contre une médiane de {1}.",
  "{0} stayed to watch.": "{0} sont restés regarder.", "{0} stayed to watch against a median of {1}.": "{0} sont restés regarder, contre une médiane de {1}.",
  "Viewers watch {0} on average.": "Les spectateurs regardent {0} en moyenne.", "Viewers watch {0} on average against a median of {1}.": "Les spectateurs regardent {0} en moyenne, contre une médiane de {1}.",
  "Re-cut {0}–{1} s (segment “{2}”), where the curve loses {3} points.": "Remonte {0}–{1} s (segment « {2} »), où la courbe perd {3} points.", "Re-cut {0}–{1} s, where the curve loses {2} points.": "Remonte {0}–{1} s, où la courbe perd {2} points.",
  "{0} shares per 1,000 views.": "{0} partages pour 1 000 vues.", "{0} shares per 1,000 views against a median of {1}.": "{0} partages pour 1 000 vues, contre une médiane de {1}.",
  "Next time, give viewers a reason to send it to a friend.": "La prochaine fois, donne une raison de l'envoyer à un ami.",
  "Nothing is weak.": "Rien n'est faible.", "To progress, work on the hook: compare the first seconds of the best video and of the weakest.": "Pour progresser, travaille l'accroche : compare les premières secondes de la meilleure vidéo et de la plus faible.",
  "To progress, work on the retention: cut what slows the middle down.": "Pour progresser, travaille la rétention : coupe ce qui ralentit le milieu.", "To progress, work on the spread: compare the ending of the best video with the weakest.": "Pour progresser, travaille la diffusion : compare la fin de la meilleure vidéo avec la plus faible.",
  "Keep this recipe: reuse its opening, its pace and its ending.": "Garde cette recette : reprends son début, son rythme et sa fin.",
  "The hook is weak on {0} of your last {1} video(s).": "L'accroche est faible sur {0} de tes {1} dernières vidéos.", "The retention is weak on {0} of your last {1} video(s).": "La rétention est faible sur {0} de tes {1} dernières vidéos.",
  "The spread is weak on {0} of your last {1} video(s).": "La diffusion est faible sur {0} de tes {1} dernières vidéos.",
  // planning
  "Timeline": "Frise", "Board by state": "Kanban par état", "Board by day": "Kanban par jour", "Search title or folder": "Chercher titre ou dossier", "Search publications": "Chercher des publications",
  "State": "État", "All states": "Tous les états", "Spread over days…": "Répartir sur des jours…", "Rhythm…": "Rythme…", "Calendar file": "Fichier calendrier", "Apply": "Appliquer",
  "Apply (changes {0} video(s) already online)": "Appliquer (modifie {0} vidéo(s) déjà en ligne)", "Zoom out": "Dézoomer", "Zoom in": "Zoomer", "Earlier": "Plus tôt", "Later": "Plus tard", "Today": "Aujourd'hui",
  "Rows": "Lignes", "Rows by channel": "Par chaîne", "Rows by video": "Par vidéo", "Free slots": "Créneaux libres", "Show published": "Afficher les publiées", "Unfold all": "Tout déplier", "Fold all": "Tout replier", "Not scheduled": "Non planifiées", "Edit the publication": "Modifier la publication",
  "Drag onto a time or a day. Drag back here to remove the time. Ctrl+click selects several.": "Glisse sur une heure ou un jour. Ramène ici pour retirer la date. Ctrl+clic pour en sélectionner plusieurs.",
  "1 d": "1 j", "2 d": "2 j", "1 wk": "1 sem.", "2 wk": "2 sem.", "1 mo": "1 mois", "Planned (server uploads)": "Planifiée (envoi par le serveur)", "Scheduled on YouTube": "Programmée sur YouTube",
  "To finish by hand": "À finir à la main", "Problem": "Problème", "{0} of 14 days covered": "{0} jours couverts sur 14", "Next: {0}": "Prochaine : {0}", "Nothing scheduled": "Rien de programmé", "{0} waiting": "{0} en attente",
  "To handle ({0})": "À traiter ({0})", "{0}: “{1}”: {2}.": "{0} : « {1} » : {2}.", "{0}: “{1}”: {2} ({3}).": "{0} : « {1} » : {2} ({3}).", "not found": "introuvable", "gave up": "abandon", "not published": "non publiée",
  "“{0}” goes out {1} but links to “{2}”, public only {3}.": "« {0} » sort {1} mais renvoie vers « {2} », publique seulement {3}.", "“{0}” goes out {1} but links to “{2}”, which has no date.": "« {0} » sort {1} mais renvoie vers « {2} », qui n'a pas de date.",
  "Move after it": "Déplacer après", "{0}: “{1}” and “{2}” go out at the same time, {3}.": "{0} : « {1} » et « {2} » sortent en même temps, {3}.", "{0}: “{1}” and “{2}” go out {3} h apart, {4}.": "{0} : « {1} » et « {2} » sortent à {3} h d'écart, {4}.",
  "Move the second": "Déplacer la seconde", "TikTok draft to finish on the phone: “{0}”.": "Brouillon TikTok à terminer sur le téléphone : « {0} ».", "{0} publication(s) not saved": "{0} publication(s) non enregistrée(s)",
  "{0} → {1}": "{0} → {1}", "and {0} more": "et {0} de plus", "unscheduled": "date retirée", "time": "date", "title": "titre", "description": "description", "tags": "tags", "visibility": "visibilité", "caption": "légende", "hashtags": "hashtags",
  "Nothing to show for these filters and dates.": "Rien à afficher pour ces filtres et ces dates.", "+ free {0}": "+ libre {0}", "Free slot {0}: fill it with the next waiting video": "Créneau libre {0} : y mettre la prochaine vidéo en attente",
  "No video waiting for this channel.": "Aucune vidéo en attente pour cette chaîne.", "Drag from “Not scheduled” to “Scheduled” or “Planned” to take the next free time, and back to remove it.": "Glisse de « Non planifiées » vers « Programmée » ou « Planifiée » pour prendre le prochain créneau libre, et en sens inverse pour le retirer.",
  "◀ Week": "◀ Semaine", "This week": "Cette semaine", "Week ▶": "Semaine ▶", "Unschedule": "Retirer la date", "Set {0}": "Mettre {0}", "Another channel: not possible": "Autre chaîne : impossible", "Drop on a time": "Dépose sur une heure",
  "This publication cannot be moved.": "Cette publication ne peut pas être déplacée.", "That time is past.": "Cette heure est passée.", "{0} publication(s) of the selection could not move.": "{0} publication(s) de la sélection n'ont pas pu bouger.",
  "{0} publications": "{0} publications", "Move to the next free time": "Au prochain créneau libre", "Shift by one day": "Décaler d'un jour", "Remove the time": "Retirer la date",
  "◀ Previous": "◀ Précédente", "Next ▶": "Suivante ▶", "The title is empty.": "Le titre est vide.", "5,000 bytes at most.": "5 000 octets au maximum.", "{0} characters at most.": "{0} caractères au maximum.", "YouTube refuses < and >.": "YouTube refuse < et >.",
  "This channel is read only for you.": "Tu n'as qu'un accès en lecture à cette chaîne.", "TikTok has this video: its texts and time can only be changed in the TikTok app.": "TikTok a cette vidéo : ses textes et sa date ne se modifient que dans l'application TikTok.",
  "This publication cannot be changed from here.": "Cette publication ne peut pas être modifiée d'ici.", "Just sent to YouTube and not read back yet: use Refresh, then edit it.": "Tout juste envoyée à YouTube et pas encore relue : clique sur Actualiser, puis modifie-la.",
  "Publication time (the server uploads then)": "Date de publication (le serveur envoie à ce moment)", "Release time on YouTube": "Mise en ligne sur YouTube", "Published {0}.": "Publiée {0}.", "Reading the texts…": "Lecture des textes…",
  "Tags, separated by commas": "Tags, séparés par des virgules", "Visibility once uploaded": "Visibilité après l'envoi", "Choosing Public or Unlisted removes the release time and shows the video right away.": "Choisir Publique ou Non répertoriée retire la programmation et montre la vidéo tout de suite.",
  "Hashtags, separated by spaces": "Hashtags, séparés par des espaces", "✓ Thumbnail on the server": "✓ Miniature sur le serveur", "○ Thumbnail on the server": "○ Miniature sur le serveur", "✓ Subtitles: {0}": "✓ Sous-titres : {0}",
  "✓ “{0}” is visible when this one goes out": "✓ « {0} » est visible quand celle-ci sort", "○ “{0}” is visible when this one goes out": "○ « {0} » est visible quand celle-ci sort", "Undo changes to this one": "Annuler ses changements",
  "Text to find": "Texte à chercher", "Replace with": "Remplacer par", "For example a link": "Par exemple un lien", "#NewTag": "#NouveauTag", "Do not change": "Ne pas changer", "Preview on {0} publications": "Prévisualiser sur {0} publications",
  "{0} publication(s) could not change.": "{0} publication(s) n'ont pas pu changer.", "Previewed; {0} publication(s) could not change.": "Aperçu prêt ; {0} publication(s) n'ont pas pu changer.", "Previewed: check, then Apply.": "Aperçu prêt : vérifie, puis Applique.",
  "Edit {0} publications together": "Modifier {0} publications ensemble", "Replace in titles and texts": "Remplacer dans les titres et textes", "Add a line at the end of the text": "Ajouter une ligne à la fin du texte", "Add a hashtag": "Ajouter un hashtag",
  "Shift the time by (days)": "Décaler la date de (jours)", "Fix the field in red first.": "Corrige d'abord le champ en rouge.", "{0} video(s) will become visible on YouTube right away. Continue?": "{0} vidéo(s) deviendront visibles sur YouTube tout de suite. Continuer ?",
  "{0} publication(s) will lose their time. Continue?": "{0} publication(s) vont perdre leur date. Continuer ?", "{0} saved, {1} refused: see the list.": "{0} enregistrée(s), {1} refusée(s) : voir la liste.", "{0} change(s) saved.": "{0} changement(s) enregistré(s).",
  "{0} waiting publication(s) of the channels and filters shown, each channel on its own, in folder order. A video going to several platforms keeps one time.": "{0} publication(s) en attente sur les chaînes et filtres affichés, chaque chaîne de son côté, dans l'ordre des dossiers. Une vidéo publiée sur plusieurs plateformes garde une seule date.",
  "First day": "Premier jour", "One every (days)": "Une tous les (jours)", "At": "À", "Preview": "Prévisualiser", "Spread over days": "Répartir sur des jours", "Nothing moved: choose a time to come.": "Rien n'a bougé : choisis une date à venir.",
  "Sun": "Dim", "Mon": "Lun", "Tue": "Mar", "Wed": "Mer", "Thu": "Jeu", "Fri": "Ven", "Sat": "Sam", "Publication rhythm": "Rythme de publication",
  "The days and time you publish on each channel: empty times show as free slots on the timeline. Kept in this browser. No day ticked: no slot.": "Les jours et l'heure de publication de chaque chaîne : les créneaux vides apparaissent sur la frise. Gardé dans ce navigateur. Aucun jour coché : pas de créneau.",
  "✓ {0} online": "✓ {0} en ligne", "◷ {0} scheduled": "◷ {0} programmée(s)", "{0} Short(s)": "{0} Short(s)", "Each video with its Shorts": "Par vidéo et ses Shorts",
  "Nothing scheduled to put in a calendar.": "Rien de programmé à mettre dans un calendrier.",
  // messages of the server
  "Account not available.": "Compte non disponible.", "Request refused (cross-site protection).": "Requête refusée (protection intersite).", "Internal error: see the server log.": "Erreur interne : voir le journal du serveur.",
  "Only a private video can be scheduled.": "Seule une vidéo privée peut être programmée.", "{0} is past.": "{0} est passée.", "A publishing run is in progress: try again in a few minutes.": "Une publication est en cours : réessaie dans quelques minutes.",
  "The title needs 1 to 100 characters, without < or >.": "Le titre doit faire 1 à 100 caractères, sans < ni >.", "The description is limited to 5000 bytes, without < or >.": "La description est limitée à 5000 octets, sans < ni >.",
  "Changed on YouTube since it was read: {0}.": "Modifié sur YouTube depuis la lecture : {0}.", "Replace it with your version?": "Remplacer par ta version ?",
};

const plain = new Map(Object.entries(FRENCH));
// the sentences with variable parts, the most precise first
const shaped = Object.entries(FRENCH).filter(([key]) => /\{\d\}/.test(key))
  .map(([key, french]) => {
    const order = [];
    const source = key.split(/\{(\d)\}/).map((part, i) => {
      if (i % 2) { order.push(Number(part)); return "([\\s\\S]+?)"; }
      return part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    }).join("");
    const numbers = key === "{0} of {1}" || key === "{0} s of {1} s"; // "of" is everywhere in sentences
    return { pattern: new RegExp(`^${source}$`), order, french, numbers, weight: key.replace(/\{\d\}/g, "").length };
  }).sort((a, b) => b.weight - a.weight);

function lookup(text, depth = 0) {
  if (plain.has(text)) return plain.get(text);
  if (depth > 3 || !/\p{L}/u.test(text)) return null;
  // several known sentences: each on its own, so that a figure never swallows the next sentence
  const sentences = text.split(/(?<=[.?]) (?=\p{Lu}|\d)/u);
  if (sentences.length > 1) {
    const done = sentences.map((s) => lookup(s, depth + 1));
    if (done.every((d) => d !== null)) return done.join(" ");
  }
  for (const { pattern, order, french, numbers } of shaped) {
    const found = pattern.exec(text);
    if (!found || (numbers && !found.slice(1).every((x) => /^[\d\s.,]+$/.test(x)))) continue;
    const parts = {};
    order.forEach((n, i) => { parts[n] = lookup(found[i + 1], depth + 1) ?? found[i + 1]; });
    return french.replace(/\{(\d)\}/g, (_, n) => parts[n] ?? "");
  }
  // several pieces in one text: "a · b", "A. B.", "weak hook, few shares"
  for (const [split, join] of [[/ · /, " · "], [/(?<=[.?]) (?=\p{Lu}|\d)/u, " "], [/, /, ", "]]) {
    const pieces = text.split(split);
    if (pieces.length < 2) continue;
    const done = pieces.map((p) => lookup(p, depth + 1));
    if (join === ", " ? done.every((d) => d !== null) : done.some((d) => d !== null)) return pieces.map((p, i) => done[i] ?? p).join(join);
  }
  return null;
}

function translate(text) {
  if (LANG !== "fr" || typeof text !== "string" || !text.trim()) return text;
  const [, before, core, after] = /^(\s*)([\s\S]*?)(\s*)$/.exec(text);
  const found = lookup(core.replace(/[\u00a0\u202f]/g, " ")); // unbreakable spaces written in the page
  return found === null ? text : before + found + after;
}

// the words written in index.html, and the switch
function translatePage() {
  document.documentElement.lang = LANG;
  if (LANG === "fr") {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (!node.parentElement.closest("script")) node.textContent = translate(node.textContent);
    }
    for (const name of ["placeholder", "title", "aria-label"]) {
      for (const node of document.querySelectorAll(`[${name}]`)) node.setAttribute(name, translate(node.getAttribute(name)));
    }
  }
  for (const button of document.querySelectorAll("#lang button")) {
    button.setAttribute("aria-pressed", String(button.dataset.lang === LANG));
    button.addEventListener("click", () => {
      if (button.dataset.lang === LANG) return;
      try { localStorage.setItem("vs-lang", button.dataset.lang); } catch { /* private window: cannot be kept */ }
      window.location.reload();
    });
  }
}
translatePage();
