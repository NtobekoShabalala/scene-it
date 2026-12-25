// The films this app knows. CATALOGUE holds the ones the matcher can recognise (their ids are the matcher's film ids);
// SUGGESTED holds films outside it that "Watch next" can put forward. Facts were checked on 2026-12-25.

export type FilmId =
  | "one_week"
  | "the_immigrant"
  | "felix_busts_a_bubble"
  | "the_skeleton_dance"
  | "big_buck_bunny"
  | "tears_of_steel"
  | "cosmos_laundromat";
export type SuggestedId = "le_squelette_joyeux" | "felix_in_the_swim" | "elephants_dream" | "gertie_the_dinosaur";
export type TitleId = FilmId | SuggestedId;

export type Service = "youtube" | "archive" | "blender" | "plex" | "hbo" | "disney";

export interface Title {
  id: TitleId;
  title: string;
  year: number;
  /** Null when no reliable length was found. */
  minutes: number | null;
  directors: string[];
  genres: string[];
}

export interface Film extends Title {
  id: FilmId;
  minutes: number;
  seconds: number;
  /** Width over height of its picture. */
  ratio: number;
  story: string;
  cast?: string[];
  /** Anything else worth a line under "See more", in order. */
  credits?: [label: string, name: string][];
  country: string;
  released: string;
  imdb?: string;
  /** Who made its pictures, where their licence asks to say so. */
  pictures?: string;
  keywords: string[];
  /** Free ones first. */
  watch: { on: Service; url: string }[];
  alike: { id: FilmId; why: string }[];
  /** How its picture sits at the top of its page, and what the picture shows. */
  hero: { height: number; position: string; alt: string };
}

export const CATALOGUE: Record<FilmId, Film> = {
  the_immigrant: {
    id: "the_immigrant",
    title: "The Immigrant",
    year: 1917,
    minutes: 24,
    seconds: 1440,
    ratio: 1.333,
    directors: ["Charlie Chaplin"],
    genres: ["Comedy", "Romance", "Silent"],
    story: "On a crowded ship to America, the Tramp befriends a young woman and her sick mother. They meet again over a restaurant meal he can’t pay for.",
    cast: ["Charlie Chaplin", "Edna Purviance", "Eric Campbell"],
    country: "United States",
    released: "17 June 1917",
    imdb: "7.5",
    keywords: ["ship", "restaurant", "New York", "love"],
    watch: [
      { on: "archive", url: "https://archive.org/details/CC_1917_06_17_TheImmigrant" },
      { on: "hbo", url: "https://www.hbomax.com/movies/immigrant/7a000853-299d-4ddf-8ecb-097f65266931" },
    ],
    alike: [
      { id: "one_week", why: "Silent comedy, 1920" },
      { id: "felix_busts_a_bubble", why: "Silent cartoon, 1926" },
      { id: "the_skeleton_dance", why: "Comedy short, 1929" },
    ],
    hero: { height: 292, position: "50% 50%", alt: "A crowd on the deck of a ship" },
  },
  one_week: {
    id: "one_week",
    title: "One Week",
    year: 1920,
    minutes: 22,
    seconds: 1336,
    ratio: 1.333,
    directors: ["Buster Keaton", "Edward F. Cline"],
    genres: ["Comedy", "Silent"],
    story: "Newlyweds get a build-it-yourself house as a gift. A jealous rival swaps the numbers on the boxes, and it goes up very wrong.",
    cast: ["Buster Keaton", "Sybil Seely", "Joe Roberts"],
    country: "United States",
    released: "1 September 1920",
    imdb: "8.1",
    keywords: ["newlyweds", "house", "rival", "storm"],
    watch: [
      { on: "archive", url: "https://archive.org/details/OneWeek1920" },
      { on: "plex", url: "https://watch.plex.tv/movie/one-week-1920" },
    ],
    alike: [
      { id: "the_immigrant", why: "Silent comedy, 1917" },
      { id: "felix_busts_a_bubble", why: "Silent cartoon, 1926" },
      { id: "the_skeleton_dance", why: "Comedy short, 1929" },
    ],
    hero: { height: 300, position: "50% 42%", alt: "A man watches a woman draw two hearts on a wooden wall" },
  },
  felix_busts_a_bubble: {
    id: "felix_busts_a_bubble",
    title: "Felix the Cat Busts a Bubble",
    year: 1926,
    minutes: 8,
    seconds: 489,
    ratio: 1.333,
    directors: ["Otto Messmer"],
    genres: ["Animation", "Comedy", "Silent"],
    story: "Felix’s owner heads to Hollywood to become a film star. Felix follows, set on ruining every screen test she gets.",
    credits: [["Producer", "Pat Sullivan"]],
    country: "United States",
    released: "31 October 1926",
    keywords: ["cat", "Hollywood", "screen test"],
    watch: [{ on: "archive", url: "https://archive.org/details/FelixBustsABubble1926" }],
    alike: [
      { id: "the_skeleton_dance", why: "Cartoon, 1929" },
      { id: "one_week", why: "Silent comedy, 1920" },
      { id: "the_immigrant", why: "Silent comedy, 1917" },
    ],
    hero: { height: 292, position: "50% 50%", alt: "Two cartoon actors outside a casting director’s office" },
  },
  the_skeleton_dance: {
    id: "the_skeleton_dance",
    title: "The Skeleton Dance",
    year: 1929,
    minutes: 6,
    seconds: 331,
    ratio: 1.357,
    directors: ["Walt Disney"],
    genres: ["Animation", "Comedy", "Horror"],
    story: "At midnight in a graveyard, skeletons climb out to dance and play tunes on each other’s bones until the rooster crows.",
    credits: [["Animator", "Ub Iwerks"], ["Music", "Carl W. Stalling"]],
    country: "United States",
    released: "22 August 1929",
    imdb: "7.6",
    keywords: ["skeletons", "graveyard", "midnight", "music"],
    watch: [
      { on: "youtube", url: "https://www.youtube.com/watch?v=vOGhAV-84iI" },
      { on: "disney", url: "https://www.disneyplus.com/browse/entity-f21892cd-a1e7-4a55-b33a-de0fa41b6437" },
    ],
    alike: [
      { id: "felix_busts_a_bubble", why: "Cartoon, 1926" },
      { id: "big_buck_bunny", why: "Cartoon comedy, 2008" },
      { id: "one_week", why: "Comedy short, 1920" },
    ],
    hero: { height: 288, position: "50% 50%", alt: "A skeleton climbs over gravestones by moonlight" },
  },
  big_buck_bunny: {
    id: "big_buck_bunny",
    title: "Big Buck Bunny",
    year: 2008,
    minutes: 11,
    seconds: 634,
    ratio: 1.778,
    directors: ["Sacha Goedegebure"],
    genres: ["Animation", "Comedy"],
    story: "A big, gentle rabbit puts up with three bullying rodents until they go too far. Then he plans a very careful revenge.",
    credits: [["Music", "Jan Morgenstern"]],
    country: "Netherlands",
    released: "10 April 2008",
    imdb: "6.4",
    pictures: "© Blender Foundation, bigbuckbunny.org, CC BY",
    keywords: ["rabbit", "forest", "revenge"],
    watch: [
      { on: "blender", url: "https://video.blender.org/w/pAQiVCgv2CsLg79KKXUoMw" },
      { on: "archive", url: "https://archive.org/details/BigBuckBunny_328" },
    ],
    alike: [
      { id: "cosmos_laundromat", why: "Also a Blender film, 2015" },
      { id: "tears_of_steel", why: "Also a Blender film, 2012" },
      { id: "the_skeleton_dance", why: "Cartoon comedy, 1929" },
    ],
    hero: { height: 232, position: "50% 50%", alt: "A big grey rabbit frowns" },
  },
  tears_of_steel: {
    id: "tears_of_steel",
    title: "Tears of Steel",
    year: 2012,
    minutes: 12,
    seconds: 734,
    ratio: 2.388,
    directors: ["Ian Hubert"],
    genres: ["Science fiction"],
    story: "In a future Amsterdam overrun by robots, a team gathers in an old church to replay one breakup and try to put things right.",
    cast: ["Derek de Lint", "Denise Rebergen", "Sergio Hasselbaink"],
    country: "Netherlands",
    released: "26 September 2012",
    imdb: "5.5",
    pictures: "© Blender Foundation, mango.blender.org, CC BY",
    keywords: ["robots", "Amsterdam", "love", "church"],
    watch: [
      { on: "blender", url: "https://video.blender.org/w/hs1zJY8mdr3iH2JNmxpeGV" },
      { on: "archive", url: "https://archive.org/details/Tears-of-Steel" },
    ],
    alike: [
      { id: "cosmos_laundromat", why: "Also a Blender film, 2015" },
      { id: "big_buck_bunny", why: "Also a Blender film, 2008" },
    ],
    hero: { height: 232, position: "62% 50%", alt: "A woman looks away, with Amsterdam behind her" },
  },
  cosmos_laundromat: {
    id: "cosmos_laundromat",
    title: "Cosmos Laundromat",
    year: 2015,
    minutes: 12,
    seconds: 730,
    ratio: 2.388,
    directors: ["Mathieu Auvray"],
    genres: ["Animation", "Science fantasy"],
    story: "Franck, a sheep who has given up on life, meets Victor, a salesman with a strange collar and a very big promise.",
    cast: ["Pierre Bokma", "Reinout Scholten van Aschat"],
    country: "Netherlands",
    released: "10 August 2015",
    imdb: "6.8",
    pictures: "© Blender Foundation, gooseberry.blender.org, CC BY",
    keywords: ["sheep", "salesman", "second chance"],
    watch: [
      { on: "youtube", url: "https://www.youtube.com/watch?v=Y-rmzh0PI3c" },
      { on: "blender", url: "https://video.blender.org/w/wfW3bDTkUhQKRnEfT9Wpeq" },
      { on: "archive", url: "https://archive.org/details/CosmosLaundromatFirstCycle" },
    ],
    alike: [
      { id: "big_buck_bunny", why: "Also a Blender film, 2008" },
      { id: "tears_of_steel", why: "Also a Blender film, 2012" },
    ],
    hero: { height: 232, position: "50% 50%", alt: "A man in a suit kneels beside a sheep" },
  },
};

export const SUGGESTED: Record<SuggestedId, Title> = {
  le_squelette_joyeux: { id: "le_squelette_joyeux", title: "Le Squelette joyeux", year: 1898, minutes: 1, directors: ["Société Lumière"], genres: ["Comedy", "Silent"] },
  felix_in_the_swim: { id: "felix_in_the_swim", title: "Felix in the Swim", year: 1922, minutes: null, directors: ["Otto Messmer"], genres: ["Animation", "Comedy", "Silent"] },
  elephants_dream: { id: "elephants_dream", title: "Elephants Dream", year: 2006, minutes: 11, directors: ["Bassam Kurdali"], genres: ["Animation", "Science fiction"] },
  gertie_the_dinosaur: { id: "gertie_the_dinosaur", title: "Gertie the Dinosaur", year: 1914, minutes: 12, directors: ["Winsor McCay"], genres: ["Animation", "Comedy", "Silent"] },
};

/** Why each suggestion is worth a look. `after` is the film that leads to it. */
export const WATCH_NEXT: { id: SuggestedId; after: FilmId; why: string }[] = [
  { id: "le_squelette_joyeux", after: "the_skeleton_dance", why: "It danced 31 years before The Skeleton Dance." },
  { id: "felix_in_the_swim", after: "felix_busts_a_bubble", why: "Same director as Felix the Cat Busts a Bubble" },
  { id: "elephants_dream", after: "cosmos_laundromat", why: "A Blender film, like Cosmos Laundromat" },
  { id: "gertie_the_dinosaur", after: "felix_busts_a_bubble", why: "A cartoon star 12 years before this Felix" },
];

export const FILMS: Film[] = Object.values(CATALOGUE);
export const TITLES: Title[] = [...FILMS, ...Object.values(SUGGESTED)];
const BY_ID = new Map<string, Title>(TITLES.map((t) => [t.id, t]));

export function isFilmId(id: string): id is FilmId {
  return Object.hasOwn(CATALOGUE, id);
}

export function isTitleId(id: string): id is TitleId {
  return BY_ID.has(id);
}

export function titleOf(id: TitleId): Title {
  return BY_ID.get(id) as Title;
}

/** Its picture, wherever a film is shown small. */
export function stillUrl(id: TitleId): string {
  return `/stills/${id}.webp`;
}

/** The picture at the top of its page, where a sharper or better one exists. */
export function heroUrl(id: FilmId): string {
  return id === "cosmos_laundromat" ? "/stills/cosmos_laundromat-moment.webp" : stillUrl(id);
}

export function lengthText(title: Title): string {
  return [String(title.year), title.minutes === null ? null : `${title.minutes} min`].filter(Boolean).join(", ");
}

/** The labelled facts under "See more". */
export function factsOf(film: Film): [label: string, value: string][] {
  const facts: [string, string | undefined][] = [
    ["Genre", film.genres.join(", ")],
    ["Cast", film.cast?.join(", ")],
    [film.directors.length > 1 ? "Directors" : "Director", film.directors.join(", ")],
    ...(film.credits ?? []),
    ["Country", film.country],
    ["Length", `${film.minutes} minutes`],
    ["Released", film.released],
    ["IMDb", film.imdb],
    ["Pictures", film.pictures],
  ];
  return facts.filter((fact): fact is [string, string] => fact[1] !== undefined);
}

/** Everything about a film that someone might type. */
function wordsAbout({ title, year, country, directors, genres, keywords, cast = [], credits = [], pictures = "" }: Film): string {
  const madeBy = pictures.split(",")[0];
  return [title, year, country, ...directors, ...genres, ...keywords, ...cast, ...credits.map(([, name]) => name), madeBy].join(" ").toLowerCase();
}

/** Films that every typed word fits. Everything when nothing was typed. */
export function searchFilms(query: string): Film[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return FILMS.filter((film) => words.every((word) => wordsAbout(film).includes(word)));
}
