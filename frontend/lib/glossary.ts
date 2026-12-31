export interface Term {
  name: string;
  /** Traduction ou nom complet. */
  subtitle?: string;
  /** Une ou deux phrases, montrées au survol du « ? ». */
  short: string;
  /** Explication détaillée, un paragraphe par élément. */
  details: string[];
  /** Ce que POKER.IA compte exactement. À revoir si `backend/app/stats` change. */
  counted?: string;
  /** À quoi sert d'analyser cet élément. */
  use: string;
  /** Valeurs courantes en cash game à 6 joueurs. */
  benchmark?: string;
  /** Identifiants des termes liés. */
  related?: string[];
}

// L'identifiant sert d'ancre : /lexique#vpip. Celui d'une stat est son nom dans l'API.
export const GLOSSARY = {
  bb: {
    name: "bb",
    subtitle: "grosse blinde, « big blind »",
    short: "L'unité de mesure du poker : la mise obligatoire la plus grosse de la table.",
    details: [
      "Avant chaque main, deux joueurs misent sans avoir le choix : la petite blinde et la grosse blinde. Tout le reste se compte en nombre de grosses blindes.",
      "Exemple : en NL2, la grosse blinde vaut 0,02 €. Un tapis de 2 € fait donc 100 bb, et un pot de 0,30 € fait 15 bb.",
    ],
    use: "Compter en bb permet de comparer des parties de limites différentes. Perdre 1 € est énorme en NL2 (50 bb) et négligeable en NL100 (1 bb).",
    related: ["result", "winrate", "stack"],
  },
  result: {
    name: "Résultat",
    short: "Tout ce que tu as gagné moins tout ce que tu as perdu, en grosses blindes (bb).",
    details: [
      "C'est la somme de tes gains et de tes pertes sur les mains choisies. Le montant en argent est affiché juste en dessous.",
      "Si tu joues plusieurs limites, le résultat en bb et celui en argent peuvent se contredire : gagner 100 bb en NL2 (2 €) puis perdre 50 bb en NL10 (5 €) donne +50 bb, mais -3 €.",
    ],
    use: "Il dit où tu en es, mais pas si tu joues bien. Sur quelques centaines de mains, la chance pèse bien plus que le niveau : regarde plutôt tes décisions et tes autres stats.",
    related: ["bb", "winrate", "margin"],
  },
  winrate: {
    name: "Gain pour 100 mains",
    subtitle: "winrate, en bb/100",
    short: "Ce que tu gagnes ou perds en moyenne toutes les 100 mains, en grosses blindes.",
    details: [
      "C'est la mesure habituelle du niveau d'un joueur de cash game. Elle ne dépend ni de la limite jouée, ni du nombre de mains.",
      "Exemple : +60 bb en 1 500 mains font 4 bb pour 100 mains.",
    ],
    counted: "Résultat en bb ÷ nombre de mains × 100. La valeur reste en gris tant que sa marge d'erreur est plus grande qu'elle.",
    use: "Sur beaucoup de mains, c'est ce qui dit si tu es gagnant à ta limite, et si tu peux envisager de monter. Sur peu de mains, il ne veut presque rien dire.",
    benchmark: "Autour de 5 bb pour 100 mains sur la durée, un joueur est déjà considéré comme solide.",
    related: ["margin", "result", "bb"],
  },
  margin: {
    name: "Marge d'erreur",
    subtitle: "« à … près »",
    short: "La part de hasard dans ton gain pour 100 mains : ton vrai niveau se situe sans doute dans cette fourchette.",
    details: [
      "Au poker, les résultats varient énormément d'une session à l'autre, même en jouant toujours aussi bien. C'est ce qu'on appelle la variance.",
      "Exemple : « +8 bb, à 20 bb près » veut dire que ton vrai gain se trouve probablement entre -12 et +28 bb. On ne sait donc pas encore si tu es gagnant.",
      "La marge diminue lentement : il faut quatre fois plus de mains pour la diviser par deux.",
    ],
    counted: "Fourchette à 95 %, calculée à partir des écarts entre tes résultats main par main.",
    use: "Elle évite de changer ton jeu après une mauvaise série, ou de te croire meilleur que tu n'es après une bonne.",
    benchmark: "En général, environ 18 bb de marge après 10 000 mains, et encore 5 à 6 bb après 100 000.",
    related: ["winrate", "sample"],
  },
  sample: {
    name: "Mains jouées et occasions",
    subtitle: "échantillon",
    short: "Le nombre de cas derrière un chiffre. Plus il est grand, plus le chiffre est fiable.",
    details: [
      "Chaque stat ne compte que les moments où l'action était possible. « 12 / 60 » sous le 3-bet veut dire : 60 occasions de surrelancer, 12 surrelances faites, soit 20 %.",
      "Certaines occasions sont rares. Après 500 mains, ton VPIP est déjà parlant, alors que ton « fold to 3-bet » ne repose peut-être que sur dix cas.",
    ],
    counted: "Une main compte dès que tu as reçu des cartes. Une stat reste en gris en dessous de 100 occasions.",
    use: "Avant de tirer une leçon d'un chiffre, regarde combien de cas il y a derrière. Avec 3 cas sur 4, « 75 % » ne prouve rien.",
    related: ["margin", "confidence"],
  },
  vpip: {
    name: "VPIP",
    subtitle: "« Voluntarily Put money In Pot »",
    short: "Le pourcentage de mains où tu mets de l'argent dans le pot par choix, avant le flop.",
    details: [
      "Il mesure combien de mains tu décides de jouer. Payer ou relancer compte. Poser ta blinde ne compte pas, puisque c'est obligatoire.",
      "Un VPIP bas décrit un joueur serré, qui attend de bonnes cartes. Un VPIP haut décrit un joueur large, qui joue beaucoup de mains.",
      "Exemple : 24 % veut dire que tu joues environ une main sur quatre.",
    ],
    counted: "Mains où tu as payé ou relancé avant le flop ÷ mains où tu as eu une décision à prendre avant le flop.",
    use: "C'est la première stat à regarder. Trop haut, tu joues des mains trop faibles et tu te retrouves dans des situations difficiles. Trop bas, tu laisses passer des coups rentables. Compare-le toujours au PFR.",
    benchmark: "Environ 20 à 28 %.",
    related: ["pfr", "range", "position", "play-style"],
  },
  pfr: {
    name: "PFR",
    subtitle: "« PreFlop Raise »",
    short: "Le pourcentage de mains où tu relances avant le flop.",
    details: [
      "Il mesure ton agressivité avant le flop. Il ne peut pas dépasser le VPIP, puisque relancer, c'est aussi jouer la main.",
      "L'écart entre les deux montre combien de fois tu te contentes de payer. Avec 24 % de VPIP et 19 % de PFR, tu relances presque toujours. Avec 35 % et 8 %, tu paies presque toujours.",
    ],
    counted: "Mains où tu as relancé au moins une fois avant le flop ÷ mains où tu as eu une décision à prendre avant le flop.",
    use: "Relancer te donne deux façons de gagner : les autres se couchent, ou tu as la meilleure main à la fin. Payer n'en donne qu'une. Un grand écart avec le VPIP signale donc souvent un jeu trop passif.",
    benchmark: "Environ 17 à 24 %, soit 3 à 6 points sous le VPIP.",
    related: ["vpip", "three_bet", "aggression"],
  },
  three_bet: {
    name: "3-bet",
    subtitle: "surrelance",
    short: "Le pourcentage de fois où tu relances par-dessus la relance d'un adversaire, avant le flop.",
    details: [
      "La grosse blinde compte comme la première mise, la relance d'un joueur comme la deuxième, et la surrelance comme la troisième : d'où le nom « 3-bet ».",
      "On surrelance avec ses très bonnes mains pour faire grossir le pot, et parfois avec des mains moyennes pour faire coucher l'adversaire.",
      "Exemple : un joueur relance à 3 bb, tu relances à 9 bb. C'est un 3-bet.",
    ],
    counted: "Surrelances ÷ fois où un seul adversaire avait relancé et où tu avais assez de jetons pour surrelancer.",
    use: "Trop bas, tu ne surrelances que tes meilleures mains : les adversaires attentifs se couchent et tu gagnes peu avec tes as. Trop haut, tu joues de gros pots avec des mains faibles.",
    benchmark: "Environ 6 à 10 %.",
    related: ["fold_to_three_bet", "pfr", "bluff", "value"],
  },
  fold_to_three_bet: {
    name: "Fold to 3-bet",
    subtitle: "se coucher face à une surrelance",
    short: "Le pourcentage de fois où tu abandonnes ta main quand un adversaire surrelance ta relance.",
    details: [
      "Tu relances, un adversaire relance par-dessus. Tu peux te coucher, payer ou relancer encore. Cette stat compte les fois où tu te couches.",
      "Se coucher souvent est normal : beaucoup de mains assez bonnes pour relancer ne le sont plus pour jouer un gros pot.",
    ],
    counted: "Fois où tu te couches ÷ fois où ta relance, la première du coup, est surrelancée.",
    use: "Trop haut, tes adversaires peuvent te surrelancer avec n'importe quoi et gagner tout de suite. Trop bas, tu paies cher pour voir le flop avec des mains dominées. Chez un adversaire, un chiffre élevé invite à le surrelancer plus souvent.",
    benchmark: "Environ 45 à 65 %.",
    related: ["three_bet", "range"],
  },
  c_bet: {
    name: "C-bet",
    subtitle: "mise de continuation, « continuation bet »",
    short: "Le pourcentage de fois où tu mises le premier au flop après avoir été le dernier à relancer avant.",
    details: [
      "En relançant avant le flop, tu as annoncé une bonne main. Miser au flop continue cette histoire, que le flop t'ait aidé ou non.",
      "Elle marche parce que l'adversaire, lui aussi, rate le flop environ deux fois sur trois avec deux cartes différentes.",
    ],
    counted: "Premières mises au flop ÷ flops où tu étais le dernier relanceur et où personne n'avait misé avant toi.",
    use: "Trop haut, tu mises sans réfléchir au flop, et on peut te payer ou te relancer plus largement. Trop bas, tu ne mises que tes bonnes mains : tes adversaires savent quand se coucher.",
    benchmark: "Environ 55 à 70 %.",
    related: ["fold_to_c_bet", "pfr", "bluff"],
  },
  fold_to_c_bet: {
    name: "Fold to c-bet",
    subtitle: "se coucher face à une mise de continuation",
    short: "Le pourcentage de fois où tu te couches au flop quand le relanceur d'avant-flop mise.",
    details: [
      "C'est l'autre côté du c-bet : cette fois, c'est ton adversaire qui a relancé avant le flop et qui mise.",
      "Se coucher sans rien est souvent correct. Mais une paire, même moyenne, ou un bon tirage suffit souvent pour continuer face à une petite mise.",
    ],
    counted: "Fois où tu te couches ÷ fois où tu fais face à un c-bet que personne n'a encore relancé.",
    use: "Trop haut, on peut te voler le pot au flop avec n'importe quelle main. Trop bas, tu t'accroches à des mains sans avenir. Chez un adversaire, un chiffre élevé dit de miser souvent, un chiffre bas dit de garder les mises pour les bonnes mains.",
    benchmark: "Environ 40 à 60 %.",
    related: ["c_bet", "pot-odds", "equity"],
  },
  aggression: {
    name: "AF",
    subtitle: "facteur d'agressivité, « aggression factor »",
    short: "Après le flop, le nombre de fois où tu mises ou relances pour chaque fois où tu paies.",
    details: [
      "Ce n'est pas un pourcentage mais un rapport. 2 veut dire que tu mises ou relances deux fois plus souvent que tu ne paies. Sous 1, tu paies plus que tu ne mises.",
      "Checker et se coucher ne comptent pas. Un joueur qui se couche beaucoup et ne paie jamais peut donc avoir un AF élevé sans être un gros bluffeur : regarde aussi son VPIP.",
    ],
    counted: "(Mises + relances) ÷ mises payées, au flop, à la turn et à la river. L'avant-flop ne compte pas.",
    use: "Trop bas, ton jeu est passif : tu laisses les autres décider du prix et tu gagnes moins avec tes bonnes mains. Trop haut, tu bluffes sans doute trop. Chez un adversaire très passif, une grosse mise annonce presque toujours une vraie main.",
    benchmark: "Environ 2 à 3,5.",
    related: ["pfr", "wtsd", "bluff", "value"],
  },
  wtsd: {
    name: "WTSD",
    subtitle: "« Went To ShowDown »",
    short: "Quand un flop est sorti et que tu es encore en jeu, le pourcentage de fois où tu vas jusqu'à montrer les cartes.",
    details: [
      "L'abattage est le moment où les joueurs encore en jeu après la river comparent leurs cartes.",
      "Cette stat montre si tu lâches facilement tes mains ou si tu veux toujours voir celle de l'autre.",
    ],
    counted: "Mains terminées à l'abattage ÷ mains où tu ne t'es pas couché avant le flop et où un flop est sorti.",
    use: "Trop haut, tu paies trop souvent jusqu'au bout avec des mains battues. Trop bas, tu te laisses pousser dehors par les mises. Chez un adversaire, un chiffre élevé dit de ne pas le bluffer et de miser cher tes bonnes mains.",
    benchmark: "Environ 25 à 30 %.",
    related: ["aggression", "showdown", "calling-station"],
  },
  "play-style": {
    name: "Style de jeu",
    subtitle: "profil",
    short: "Un résumé de ta façon de jouer avant le flop : combien de mains tu joues, et si tu relances ou si tu paies.",
    details: [
      "Deux questions suffisent à décrire un joueur. Joue-t-il peu de mains (serré) ou beaucoup (large) ? Relance-t-il (agressif) ou paie-t-il (passif) ?",
      "« Indéterminé » n'est pas un défaut : soit il manque des mains, soit ton jeu se situe entre deux styles.",
    ],
    counted: "Il faut au moins 30 mains. Le style vient de ton VPIP et de ton PFR estimés, comparés aux limites affichées dans le tableau.",
    use: "Connaître ton style montre l'image que tu donnes aux autres et tes défauts probables. Connaître celui d'un adversaire dit comment jouer contre lui.",
    related: ["vpip", "pfr", "nit", "tag", "calling-station", "maniac"],
  },
  nit: {
    name: "Nit",
    subtitle: "joueur très serré",
    short: "Un joueur qui joue très peu de mains, presque seulement les meilleures.",
    details: [
      "Il perd rarement gros, mais gagne peu : ses adversaires savent qu'il a une bonne main dès qu'il mise, et se couchent.",
    ],
    counted: "VPIP estimé sous 15 %.",
    use: "Face à lui, vole ses blindes souvent et prends ses relances au sérieux. Si c'est toi, ajoute des mains quand tu es bien placé, surtout au bouton.",
    related: ["play-style", "vpip", "position"],
  },
  tag: {
    name: "TAG (serré-agressif)",
    subtitle: "« tight-aggressive »",
    short: "Un joueur qui choisit ses mains et relance le plus souvent quand il en joue une.",
    details: [
      "C'est le style conseillé pour apprendre. Il évite les situations difficiles et garde l'initiative, avec un jeu simple et solide.",
    ],
    counted: "VPIP estimé de 18 à 25 % et PFR estimé de 15 à 22 %.",
    use: "C'est une bonne cible pour ton propre jeu. Face à un TAG, évite les coups moyens et cherche des adversaires plus faibles à la table.",
    related: ["play-style", "vpip", "pfr", "gto"],
  },
  "calling-station": {
    name: "Calling station",
    subtitle: "joueur qui paie tout",
    short: "Un joueur qui joue beaucoup de mains et paie presque tout, sans souvent relancer.",
    details: [
      "Il veut voir la suite et n'aime pas se coucher. C'est un profil courant aux petites limites, et souvent celui qui perd le plus.",
    ],
    counted: "VPIP estimé au-dessus de 35 % et PFR estimé sous 12 %.",
    use: "Face à lui, ne bluffe presque pas et mise cher tes bonnes mains : il paiera. Si c'est toi, joue moins de mains et relance celles que tu gardes.",
    related: ["play-style", "wtsd", "value"],
  },
  maniac: {
    name: "Maniaque",
    subtitle: "joueur très agressif",
    short: "Un joueur qui joue énormément de mains et relance sans arrêt.",
    details: [
      "Il met tout le monde sous pression, mais mise trop souvent avec rien. Ses résultats varient beaucoup d'une session à l'autre.",
    ],
    counted: "VPIP estimé au-dessus de 40 % et PFR estimé au-dessus de 30 %.",
    use: "Face à lui, laisse-le bluffer et paie avec plus de mains que d'habitude. Si c'est toi, choisis mieux tes mains et tes bluffs.",
    related: ["play-style", "aggression", "bluff"],
  },
  confidence: {
    name: "Confiance",
    short: "À quel point on peut se fier au style affiché, selon le nombre de cas observés.",
    details: [
      "« Faible » : trop peu de cas, le style peut encore changer. « Moyenne » : la tendance est là. « Élevée » : le style est bien établi.",
    ],
    counted: "Le niveau de la stat la moins sûre parmi celles qui donnent le style. Pour le VPIP et le PFR : moyenne à partir de 100 occasions, élevée à partir de 200.",
    use: "Elle évite de changer ton jeu, ou de cataloguer un adversaire, sur un chiffre dû au hasard.",
    related: ["sample", "estimate", "play-style"],
  },
  estimate: {
    name: "Valeur estimée",
    subtitle: "lissage",
    short: "Ton chiffre, rapproché de la moyenne de tes adversaires tant qu'il repose sur peu de mains.",
    details: [
      "Avec peu de mains, un chiffre brut est trompeur : jouer 5 mains sur les 10 premières donne 50 %, sans que tu joues vraiment une main sur deux.",
      "L'estimation part donc de la moyenne des adversaires, puis suit ton vrai chiffre à mesure que tu joues.",
    ],
    counted: "Pour le VPIP, c'est comme ajouter 20 mains jouées à la moyenne des adversaires ; pour le PFR, 30. Après quelques centaines de mains, l'effet est presque nul.",
    use: "Elle donne un style plus juste dès les premières mains, sans sauter d'un profil à l'autre.",
    related: ["sample", "confidence", "play-style"],
  },
  "average-opponent": {
    name: "Adversaire moyen",
    subtitle: "profil de la population",
    short: "Tous tes adversaires réunis, comme s'ils n'étaient qu'un seul joueur.",
    details: [
      "Sur un site très fréquenté, tu recroises rarement les mêmes joueurs. Tu n'as donc que quelques mains sur chacun, mais beaucoup sur l'ensemble.",
      "Un joueur avec qui tu as passé des heures pèse plus dans la moyenne qu'un joueur croisé deux fois.",
    ],
    counted: "Toutes les mains de tes adversaires, sans les tiennes. Une tendance n'est signalée qu'avec au moins 50 occasions, 10 joueurs, et une fourchette entièrement hors du repère.",
    use: "Contre un inconnu, c'est la meilleure information disponible. S'ils paient trop en moyenne, tu bluffes moins ; s'ils se couchent trop, tu mises plus souvent. Dès qu'un joueur montre autre chose, fie-toi à lui.",
    related: ["likely-range", "regular", "play-style"],
  },
  "likely-range": {
    name: "Fourchette",
    subtitle: "intervalle à 95 %",
    short: "Là où se trouve sans doute la vraie moyenne. Plus elle est étroite, plus le chiffre est fiable.",
    details: [
      "Exemple : « 35 %, fourchette 30 à 41 % » veut dire que la vraie moyenne de tes adversaires est très probablement entre 30 et 41 %.",
      "Elle se resserre avec le nombre de mains, mais aussi avec le nombre de joueurs différents : 100 mains d'un seul joueur ne disent presque rien des autres.",
    ],
    counted: "Intervalle de Wilson à 95 %, élargi quand les joueurs diffèrent beaucoup entre eux.",
    use: "Elle évite d'adapter ton jeu à un chiffre dû au hasard. Si elle déborde sur le repère, attends d'avoir plus de mains.",
    related: ["sample", "margin", "average-opponent"],
  },
  regular: {
    name: "Habitué",
    subtitle: "« regular », « reg »",
    short: "Un joueur que tu croises souvent. Ici, à partir de 100 mains avec toi.",
    details: [
      "Avec 100 mains, son VPIP et son PFR commencent à être parlants. Les autres stats, comme le 3-bet, en demandent bien plus.",
    ],
    counted: "Mains où vous avez tous les deux reçu des cartes, du joueur le plus croisé au moins croisé.",
    use: "Ce sont les seuls adversaires pour lesquels un profil personnel vaut mieux que l'adversaire moyen.",
    related: ["average-opponent", "play-style", "confidence"],
  },
  streets: {
    name: "Préflop, flop, turn, river",
    subtitle: "les tours de mise",
    short: "Les quatre étapes d'une main, avec un tour de mise à chacune.",
    details: [
      "Préflop : chacun n'a que ses deux cartes. Flop : trois cartes communes arrivent. Turn : une quatrième. River : la cinquième et dernière.",
      "Les cartes communes forment le « board ». Chacun fait la meilleure main de cinq cartes avec les siennes et celles du board.",
    ],
    use: "Regarder tes stats étape par étape montre où se trouvent tes erreurs. Les plus chères se font souvent à la turn et à la river, quand le pot est gros.",
    related: ["showdown", "c_bet"],
  },
  showdown: {
    name: "Abattage",
    subtitle: "« showdown »",
    short: "La fin d'une main, quand les joueurs encore en jeu montrent leurs cartes.",
    details: [
      "Il a lieu si au moins deux joueurs ne se sont pas couchés après la river. Sinon, le dernier joueur en jeu gagne sans rien montrer.",
    ],
    use: "C'est le seul moment où l'on voit les cartes adverses. Compare ce que l'adversaire montre à la façon dont il a misé : tu sauras mieux le lire la prochaine fois.",
    related: ["wtsd", "streets"],
  },
  position: {
    name: "Position",
    subtitle: "UTG, HJ, CO, BTN, SB, BB",
    short: "Ta place à table par rapport au bouton. Plus tu parles tard, plus tu as d'informations.",
    details: [
      "À 6 joueurs, dans l'ordre de parole avant le flop : UTG, HJ, CO, bouton (BTN), petite blinde (SB) et grosse blinde (BB).",
      "Après le flop, le bouton parle en dernier : il sait ce que tous les autres ont fait avant de décider. C'est la meilleure place.",
    ],
    use: "On joue peu de mains en début de parole et beaucoup plus au bouton. Si tu joues autant de mains partout, c'est un défaut facile à corriger, avec la page Ranges.",
    related: ["range", "vpip"],
  },
  stack: {
    name: "Tapis",
    subtitle: "« stack »",
    short: "Les jetons qu'un joueur a devant lui. « Faire tapis », c'est tous les miser.",
    details: [
      "Seul le plus petit tapis des deux joueurs compte dans un duel : on ne peut pas perdre plus que ce que l'autre peut miser. On parle de tapis effectif.",
    ],
    use: "La bonne décision dépend du tapis. Avec 20 bb, une bonne paire suffit souvent pour tout miser. Avec 200 bb, il faut être bien plus prudent.",
    related: ["bb"],
  },
  range: {
    name: "Range",
    subtitle: "éventail de mains",
    short: "L'ensemble des mains qu'un joueur peut avoir dans une situation donnée.",
    details: [
      "On ne connaît jamais la main exacte d'un adversaire. On imagine donc toutes les mains avec lesquelles il aurait joué ainsi, puis on en retire à chaque nouvelle action.",
      "Exemple : un joueur très serré relance en début de parole. Sa range se limite à peu près aux grosses paires et aux as avec une forte carte.",
    ],
    use: "Raisonner en range évite de deviner une seule main au hasard. La page Ranges montre les mains à jouer selon ta position.",
    related: ["position", "equity"],
  },
  equity: {
    name: "Equity",
    subtitle: "part du pot",
    short: "Tes chances de gagner le pot si toutes les cartes étaient distribuées sans autre mise.",
    details: [
      "Les partages comptent aussi, pour la part que tu reçois.",
      "Exemple : avant le flop, une paire d'as a environ 80 % d'equity contre une paire de rois.",
    ],
    use: "Comparée à la cote du pot, elle dit si payer est rentable. Dans l'analyse d'une main, « Ton equity » doit dépasser « Equity nécessaire » pour que payer rapporte.",
    related: ["pot-odds", "range"],
  },
  "pot-odds": {
    name: "Cote du pot",
    subtitle: "« pot odds », equity nécessaire",
    short: "Le prix à payer comparé à ce que tu peux gagner. Elle donne l'equity minimale pour payer.",
    details: [
      "Le calcul : montant à payer ÷ (pot, mise adverse comprise, + montant à payer).",
      "Exemple : le pot fait 10 bb, l'adversaire mise 5 bb. Tu paies 5 bb pour un pot final de 20 bb : il te faut au moins 25 % d'equity.",
    ],
    use: "C'est le calcul le plus utile pour décider de payer ou non, surtout avec un tirage. Il remplace une impression par un chiffre.",
    related: ["equity", "fold_to_c_bet"],
  },
  value: {
    name: "Miser pour la valeur",
    subtitle: "« value bet »",
    short: "Miser avec une bonne main pour être payé par une main moins bonne.",
    details: [
      "Avant de miser, demande-toi quelles mains plus faibles vont payer. S'il n'y en a pas, ce n'est pas une mise pour la valeur.",
    ],
    use: "Aux petites limites, l'essentiel des gains vient de là : beaucoup d'adversaires paient trop. Vérifie que tu ne checkes pas tes bonnes mains.",
    related: ["bluff", "calling-station", "aggression"],
  },
  bluff: {
    name: "Bluff",
    short: "Miser avec une main faible pour faire coucher une main meilleure.",
    details: [
      "Un bluff rapporte s'il fait coucher l'adversaire assez souvent. En misant la moitié du pot sans aucune chance de gagner autrement, il doit réussir au moins une fois sur trois.",
      "Le semi-bluff est plus sûr : tu mises avec un tirage, qui peut encore devenir la meilleure main si tu es payé.",
    ],
    use: "Repère contre qui tu bluffes. Face à un joueur qui paie tout, c'est de l'argent perdu ; face à un joueur très serré, c'est souvent rentable.",
    related: ["value", "c_bet", "three_bet"],
  },
  gto: {
    name: "GTO",
    subtitle: "« Game Theory Optimal »",
    short: "Une façon de jouer équilibrée, conçue pour que personne ne puisse en profiter.",
    details: [
      "Elle mélange bonnes mains et bluffs dans des proportions calculées par des logiciels, appelés solveurs.",
      "Elle ne cherche pas à profiter des erreurs d'un adversaire précis. Contre un joueur faible, s'adapter à ses défauts rapporte davantage.",
    ],
    use: "C'est un point de départ quand tu ne sais rien de l'adversaire. Tu t'en écartes ensuite selon son profil.",
    related: ["play-style", "range"],
  },
} as const satisfies Record<string, Term>;

export type TermId = keyof typeof GLOSSARY;

export const GROUPS: [string, TermId[]][] = [
  ["Résultats", ["result", "winrate", "margin", "sample", "bb"]],
  ["Stats avant le flop", ["vpip", "pfr", "three_bet", "fold_to_three_bet"]],
  ["Stats après le flop", ["c_bet", "fold_to_c_bet", "aggression", "wtsd"]],
  ["Styles de jeu", ["play-style", "nit", "tag", "calling-station", "maniac", "confidence", "estimate"]],
  ["Adversaires", ["average-opponent", "likely-range", "regular"]],
  [
    "Vocabulaire de base",
    ["streets", "position", "stack", "range", "equity", "pot-odds", "value", "bluff", "showdown", "gto"],
  ],
];

/** Terme qui explique un style de l'API, s'il est dans le lexique. */
export const styleTerm = (name: string) =>
  (Object.keys(GLOSSARY) as TermId[]).find((id) => GLOSSARY[id].name === name);
