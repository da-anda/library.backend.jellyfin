# Jellyfin API — condensed reference for the Kodi library backend

Source: `jellyfin-openapi-stable.json` (Jellyfin 12.1.0,
OpenAPI 3.0.4). Read-only side only: item queries, collection
navigation, search, images. Auth, playback and metadata-editing endpoints that
`resources/lib/jellyfin/client.py` already wraps are not repeated here.

Conventions:

- All list endpoints accept `startIndex` / `limit` (or `limit` / `offset` on
  `/Items`) and return `BaseItemDtoQueryResult` = `{ Items: BaseItemDto[],
  TotalRecordCount, StartIndex }` unless noted.
- IDs are GUIDs (opaque strings). `userId` is required on most endpoints.
- `fields` selects optional extra data; allowed values are the `ItemFields`
  enum below.
- Image URL pattern: `/Items/{itemId}/Images/{imageType}/{imageTag}?maxWidth=…`
  (and per-index variant). `ImageTags` on an item carries the tags.

## 1. Item query — `GET /Items`

The workhorse. 88 query parameters (spec order):

| name | type |
| --- | --- |
| userId | string (uuid) |
| maxOfficialRating | string |
| hasThemeSong | boolean |
| hasThemeVideo | boolean |
| hasSubtitles | boolean |
| hasSpecialFeature | boolean |
| hasTrailer | boolean |
| adjacentTo | string (uuid) |
| indexNumber | integer (int32) |
| parentIndexNumber | integer (int32) |
| hasParentalRating | boolean |
| isHd | boolean |
| is4K | boolean |
| locationTypes | LocationType[] |
| excludeLocationTypes | LocationType[] |
| isMissing | boolean |
| isUnaired | boolean |
| minCommunityRating | number (double) |
| minCriticRating | number (double) |
| minPremiereDate | string (date-time) |
| minDateLastSaved | string (date-time) |
| minDateLastSavedForUser | string (date-time) |
| maxPremiereDate | string (date-time) |
| hasOverview | boolean |
| hasImdbId | boolean |
| hasTmdbId | boolean |
| hasTvdbId | boolean |
| isMovie | boolean |
| isSeries | boolean |
| isNews | boolean |
| isKids | boolean |
| isSports | boolean |
| excludeItemIds | string (uuid)[] |
| startIndex | integer (int32) |
| limit | integer (int32) |
| recursive | boolean |
| searchTerm | string |
| sortOrder | SortOrder[] |
| parentId | string (uuid) |
| fields | ItemFields[] |
| excludeItemTypes | BaseItemKind[] |
| includeItemTypes | BaseItemKind[] |
| filters | ItemFilter[] |
| isFavorite | boolean |
| mediaTypes | MediaType[] |
| imageTypes | ImageType[] |
| sortBy | ItemSortBy[] |
| isPlayed | boolean |
| genres | string[] |
| officialRatings | string[] |
| tags | string[] |
| years | integer (int32)[] |
| enableUserData | boolean |
| imageTypeLimit | integer (int32) |
| enableImageTypes | ImageType[] |
| person | string |
| personIds | string (uuid)[] |
| personTypes | string[] |
| studios | string[] |
| artists | string[] |
| excludeArtistIds | string (uuid)[] |
| artistIds | string (uuid)[] |
| albumArtistIds | string (uuid)[] |
| contributingArtistIds | string (uuid)[] |
| albums | string[] |
| albumIds | string (uuid)[] |
| ids | string (uuid)[] |
| videoTypes | VideoType[] |
| minOfficialRating | string |
| isLocked | boolean |
| isPlaceHolder | boolean |
| hasOfficialRating | boolean |
| collapseBoxSetItems | boolean |
| minWidth | integer (int32) |
| minHeight | integer (int32) |
| maxWidth | integer (int32) |
| maxHeight | integer (int32) |
| is3D | boolean |
| seriesStatus | SeriesStatus[] |
| nameStartsWithOrGreater | string |
| nameStartsWith | string |
| nameLessThan | string |
| studioIds | string (uuid)[] |
| genreIds | string (uuid)[] |
| audioLanguages | string[] |
| subtitleLanguages | string[] |
| enableTotalRecordCount | boolean |
| enableImages | boolean |

### Enums used by query parameters

| enum | values |
| --- | --- |
| ItemFields (`fields`) | AirTime, CanDelete, CanDownload, ChannelInfo, Chapters, Trickplay, ChildCount, CumulativeRunTimeTicks, CustomRating, DateCreated, DateLastMediaAdded, DisplayPreferencesId, Etag, ExternalUrls, Genres, ItemCounts, MediaSourceCount, MediaSources, OriginalTitle, Overview, ParentId, Path, People, PlayAccess, ProductionLocations, ProviderIds, PrimaryImageAspectRatio, RecursiveItemCount, Settings, SeriesStudio, SortName, SpecialEpisodeNumbers, Studios, Taglines, Tags, RemoteTrailers, MediaStreams, SeasonUserData, DateLastRefreshed, DateLastSaved, RefreshState, ChannelImage, EnableMediaSourceDisplay, Width, Height, ExtraIds, LocalTrailerCount, IsHD, SpecialFeatureCount |
| ItemFilter (`filters`) | IsFolder, IsNotFolder, IsUnplayed, IsPlayed, IsFavorite, IsResumable, Likes, Dislikes, IsFavoriteOrLikes |
| ItemSortBy (`sortBy`) | Default, AiredEpisodeOrder, Album, AlbumArtist, Artist, DateCreated, OfficialRating, DatePlayed, PremiereDate, StartDate, SortName, Name, Random, Runtime, CommunityRating, ProductionYear, PlayCount, CriticRating, IsFolder, IsUnplayed, IsPlayed, SeriesSortName, VideoBitRate, AirTime, Studio, IsFavoriteOrLiked, DateLastContentAdded, SeriesDatePlayed, ParentIndexNumber, IndexNumber |
| SortOrder (`sortOrder`) | Ascending, Descending |
| MediaType (`mediaTypes`) | Unknown, Video, Audio, Photo, Book |
| ImageType (`imageTypes` / `enableImageTypes`) | Primary, Art, Backdrop, Banner, Logo, Thumb, Disc, Box, Screenshot, Menu, Chapter, BoxRear, Profile |

### Related item endpoints

| endpoint | response | notes |
| --- | --- | --- |
| `GET /Items/{itemId}` | `BaseItemDto` | single item detail |
| `GET /Items/Latest` | query result | `mediaTypes`, `parentId`, `limit`, … |
| `GET /Items/Root` | `BaseItemRootFolder` | server root folders |
| `GET /Items/Suggestions` | suggestions | for the home screen, not needed |
| `GET /Items/Counts` | counts | per-user item counts |
| `DELETE /Items` | — | delete by `ids` (backend `delete_media`) |

## 2. Item shape — `BaseItemDto`

All item types (Movie, Series, Episode, Season, Audio, MusicAlbum, MusicArtist,
MusicGenre, Person, Studio, Genre, BoxSet, Playlist, … — see `BaseItemKind`)
use the same DTO. 155 properties (spec order):

| name | type |
| --- | --- |
| Name | string |
| OriginalTitle | string |
| ServerId | string |
| Id | string (uuid) |
| Etag | string |
| SourceType | string |
| PlaylistItemId | string |
| DateCreated | string (date-time) |
| DateLastMediaAdded | string (date-time) |
| ExtraType | enum: Unknown, Clip, Trailer, BehindTheScenes, DeletedScene, Interview, … (12 total) |
| AirsBeforeSeasonNumber | integer (int32) |
| AirsAfterSeasonNumber | integer (int32) |
| AirsBeforeEpisodeNumber | integer (int32) |
| CanDelete | boolean |
| CanDownload | boolean |
| HasLyrics | boolean |
| HasSubtitles | boolean |
| PreferredMetadataLanguage | string |
| PreferredMetadataCountryCode | string |
| Container | string |
| SortName | string |
| ForcedSortName | string |
| Video3DFormat | enum: HalfSideBySide, FullSideBySide, FullTopAndBottom, HalfTopAndBottom, MVC |
| PremiereDate | string (date-time) |
| ExternalUrls | ExternalUrl[] |
| MediaSources | MediaSourceInfo[] |
| CriticRating | number |
| ProductionLocations | string[] |
| Path | string |
| EnableMediaSourceDisplay | boolean |
| OfficialRating | string |
| CustomRating | string |
| ChannelId | string (uuid) |
| ChannelName | string |
| Overview | string |
| Taglines | string[] |
| Genres | string[] |
| CommunityRating | number |
| CumulativeRunTimeTicks | integer |
| RunTimeTicks | integer |
| PlayAccess | enum: Full, None |
| AspectRatio | string |
| ProductionYear | integer (int32) |
| IsPlaceHolder | boolean |
| Number | string |
| ChannelNumber | string |
| IndexNumber | integer (int32) |
| IndexNumberEnd | integer (int32) |
| ParentIndexNumber | integer (int32) |
| RemoteTrailers | MediaUrl[] |
| ProviderIds | object (map) |
| IsHD | boolean |
| IsFolder | boolean |
| ParentId | string (uuid) |
| Type | enum: AggregateFolder, Audio, AudioBook, BasePluginFolder, Book, BoxSet, … (37 total) |
| People | BaseItemPerson[] |
| Studios | NameGuidPair[] |
| GenreItems | NameGuidPair[] |
| ParentLogoItemId | string (uuid) |
| ParentBackdropItemId | string (uuid) |
| ParentBackdropImageTags | string[] |
| LocalTrailerCount | integer (int32) |
| UserData | UserItemDataDto |
| RecursiveItemCount | integer (int32) |
| ChildCount | integer (int32) |
| SeriesName | string |
| SeriesId | string (uuid) |
| SeasonId | string (uuid) |
| SpecialFeatureCount | integer (int32) |
| DisplayPreferencesId | string |
| Status | string |
| AirTime | string |
| AirDays | DayOfWeek[] |
| Tags | string[] |
| PrimaryImageAspectRatio | number (double) |
| Artists | string[] |
| ArtistItems | NameGuidPair[] |
| Album | string |
| CollectionType | enum: unknown, movies, tvshows, music, musicvideos, trailers, … (13 total) |
| DisplayOrder | string |
| AlbumId | string (uuid) |
| AlbumPrimaryImageTag | string |
| SeriesPrimaryImageTag | string |
| AlbumArtist | string |
| AlbumArtists | NameGuidPair[] |
| SeasonName | string |
| MediaStreams | MediaStream[] |
| VideoType | enum: VideoFile, Iso, Dvd, BluRay |
| PartCount | integer (int32) |
| MediaSourceCount | integer (int32) |
| ImageTags | object (map) |
| BackdropImageTags | string[] |
| ScreenshotImageTags | string[] |
| ParentLogoImageTag | string |
| ParentArtItemId | string (uuid) |
| ParentArtImageTag | string |
| SeriesThumbImageTag | string |
| ImageBlurHashes | object |
| SeriesStudio | string |
| ParentThumbItemId | string (uuid) |
| ParentThumbImageTag | string |
| ParentPrimaryImageItemId | string (uuid) |
| ParentPrimaryImageTag | string |
| Chapters | ChapterInfo[] |
| Trickplay | object (map) |
| LocationType | enum: FileSystem, Remote, Virtual, Offline |
| IsoType | enum: Dvd, BluRay |
| MediaType | enum: Unknown, Video, Audio, Photo, Book |
| EndDate | string (date-time) |
| LockedFields | MetadataField[] |
| TrailerCount | integer (int32) |
| MovieCount | integer (int32) |
| SeriesCount | integer (int32) |
| ProgramCount | integer (int32) |
| EpisodeCount | integer (int32) |
| SongCount | integer (int32) |
| AlbumCount | integer (int32) |
| ArtistCount | integer (int32) |
| MusicVideoCount | integer (int32) |
| LockData | boolean |
| Width | integer (int32) |
| Height | integer (int32) |
| CameraMake | string |
| CameraModel | string |
| Software | string |
| ExposureTime | number (double) |
| FocalLength | number (double) |
| ImageOrientation | enum: TopLeft, TopRight, BottomRight, BottomLeft, LeftTop, RightTop, … (8 total) |
| Aperture | number (double) |
| ShutterSpeed | number (double) |
| Latitude | number (double) |
| Longitude | number (double) |
| Altitude | number (double) |
| IsoSpeedRating | integer (int32) |
| SeriesTimerId | string |
| ProgramId | string |
| ChannelPrimaryImageTag | string |
| StartDate | string (date-time) |
| CompletionPercentage | number (double) |
| IsRepeat | boolean |
| EpisodeTitle | string |
| ChannelType | enum: TV, Radio |
| Audio | enum: Mono, Stereo, Dolby, DolbyDigital, Thx, Atmos |
| IsMovie | boolean |
| IsSports | boolean |
| IsSeries | boolean |
| IsLive | boolean |
| IsNews | boolean |
| IsKids | boolean |
| IsPremiere | boolean |
| TimerId | string |
| NormalizationGain | number |
| AlbumNormalizationGain | number |
| CurrentProgram | BaseItemDto |
| OriginalLanguage | string |

`BaseItemKind` (the `Type` values) includes the navigation kinds:
`Genre`, `MusicGenre`, `Person`, `Studio`, `Year`, `BoxSet`, `Playlist`,
`CollectionFolder`, `MusicArtist`.

### People on items

`People` is `BaseItemPerson[]`:

| name | type |
| --- | --- |
| Name | string |
| Id | string (uuid) |
| Role | string |
| Type | enum: Unknown, Actor, Director, Composer, Writer, GuestStar, Producer, Conductor, Lyricist, Arranger, Engineer, Mixer, Remixer, Creator, Artist, AlbumArtist, Author, Illustrator, Penciller, Inker, Colorist, Letterer, CoverArtist, Editor, Translator, Narrator |
| PrimaryImageTag | string |

## 3. Collection / navigation endpoints

These power the Kodi "collections" overview (genres, actors, sets, …) and the
drill-in lists.

| endpoint | returns | useful params |
| --- | --- | --- |
| `GET /Genres` | query result of `Genre` items | `parentId`, `includeItemTypes`, `fields`, `searchTerm`, name paging (`nameStartsWith`, …), `sortBy` |
| `GET /Genres/{genreName}` | `BaseItemDto` (the genre item) | `userId` |
| `GET /Persons` | query result of `Person` items | `personTypes`, `excludePersonTypes` (values = `PersonKind`, e.g. `Actor`, `Director`, `Writer`), `appearsInItemId`, `parentId` |
| `GET /Studios` | query result of `Studio` items | `parentId`, `includeItemTypes`, `fields`, name paging |
| `GET /Artists` | query result of `MusicArtist` items | `parentId`, `includeItemTypes`, `mediaTypes`, `genreIds`, `studioIds`, `personIds`, … |
| `GET /Years` | query result of `Year` items | `parentId`, `recursive`, `mediaTypes`, `includeItemTypes` |
| `GET /Years/{year}` | `BaseItemDto` (the year item itself, not a list) | `userId` |
| `GET /Items/Filters` | `{ Genres, Tags, OfficialRatings, Years }` (strings) | `userId`, `parentId`, `includeItemTypes`, `mediaTypes` |

### Music genres

There is **no plain `GET /MusicGenres` list endpoint** (only
`GET /MusicGenres/{genreName}` and `/MusicGenres/InstantMix`). List music
genres as items: `GET /Items?IncludeItemTypes=MusicGenre&Recursive=true&ParentId=<library>`
(or per mediaType). Drill-in uses the same `genreIds` param as movies.

### Box sets — Kodi "sets"

Jellyfin **box sets** are the counterpart of Kodi **sets** (the UI labels the
box-set feature "Collections"). A box set is a regular folder-like item of kind
`BoxSet`:

- List sets: `GET /Items?IncludeItemTypes=BoxSet&Recursive=true&ParentId=<library>`
- Drill into a set: `GET /Items?ParentId=<boxSetId>` (its children)

The OpenAPI does **not** document a `setIds` filter on `GET /Items` nor
`Set`/`SetId` properties on items — the folder approach above is the
documented mechanism.

- The box sets a movie is in: `GET /Items/{itemId}/Collections` ("the
  collections that include the specified item"; Jellyfin's UI calls box sets
  collections). One request per movie, so only for a movie asked for on its own.

> **Naming trap:** playlists (`Playlist`) and library folders
> (`CollectionFolder`) are **not** Kodi sets.

### Tags, years, countries

- Tags: no ID-based server filter; `GET /Items?Tags=<tagName>` filters by
  name (names are the identifiers; node id = tag name).
- Years: `GET /Items?Years=<int>` server filter; list via `GET /Years` or
  `GET /Items/Filters`.
- Countries: no server-side filter or list endpoint — unsupported.

### Versions — Kodi "variants"

The versions of a movie are its media sources (`MediaSources`,
`MediaSourceCount`). Grouping items into versions of one, from
`Jellyfin.Api/Controllers/VideosController.cs` (master, checked 2026-12-26):

- Merge: `POST /Videos/MergeVersions?ids=<id>,<id>,…` (at least two).
- Split: `DELETE /Videos/{itemId}/AlternateSources` splits the whole group
  (given any member, it switches to the primary item); there is no call that
  removes a single version. Removing one means splitting and merging the
  rest again.
- Both require an admin user (`Policies.RequiresElevation`).
- The default version can't be chosen. On merge, Jellyfin makes one item the
  primary: the first (by id) that already has several sources and isn't a
  version of another; otherwise plain video files before 3D and non-file
  types, then the widest default video stream. Splitting and merging again
  gives the same choice.

So the add-on can offer `managevariants` only when logged in as an admin,
and never `setdefaultvariant`. Seen by the user: after merging, a disc stub
became the primary of many movies, so playback failed until another version
was chosen; the add-on leaves stubs out (`isPlaceHolder=false`).

## 4. Search — `GET /Search/Hints`

Returns `SearchHintResult` = `{ SearchHints: SearchHint[], TotalRecordCount }`.

| startIndex | integer (int32) |
| limit | integer (int32) |
| userId | string (uuid) |
| searchTerm | string |
| includeItemTypes | BaseItemKind[] |
| excludeItemTypes | BaseItemKind[] |
| mediaTypes | MediaType[] |
| parentId | string (uuid) |
| isMovie | boolean |
| isSeries | boolean |
| isNews | boolean |
| isKids | boolean |
| isSports | boolean |
| includePeople | boolean |
| includeMedia | boolean |
| includeGenres | boolean |
| includeStudios | boolean |
| includeArtists | boolean |

`includePeople` / `includeGenres` / `includeStudios` / `includeArtists` add
matching people/genres/studios to the hint list.

## 5. Kodi group → Jellyfin mapping (Stage 8)

| Kodi group | node list | drill-in `GET /Items` filter | node id |
| --- | --- | --- | --- |
| genres (movies, tvshows) | `GET /Genres?ParentId=<lib>` | `genreIds=[<id>]` | genre GUID |
| genres (music) | `GET /Items?IncludeItemTypes=MusicGenre&Recursive=true&ParentId=<lib>` | `genreIds=[<id>]` (+ `mediaTypes=Audio`) | genre GUID |
| actors | `GET /Persons?personTypes=Actor` | `personIds=[<id>]&personTypes=Actor` | person GUID |
| directors | `GET /Persons?personTypes=Director` | `personIds=[<id>]&personTypes=Director` | person GUID |
| writers | `GET /Persons?personTypes=Writer` | `personIds=[<id>]&personTypes=Writer` | person GUID |
| studios | `GET /Studios?ParentId=<lib>` | `studioIds=[<id>]` | studio GUID |
| years | `GET /Years?ParentId=<lib>` | `Years=[<year>]` | year (string) |
| sets (box sets) | `GET /Items?IncludeItemTypes=BoxSet&Recursive=true&ParentId=<lib>` | `ParentId=<boxSetId>` (folder) | box-set GUID |
| artists (music) | `GET /Artists?ParentId=<lib>` | `artistIds=[<id>]` | artist GUID |
| albums (music) | `GET /Items?IncludeItemTypes=MusicAlbum&ParentId=<lib>` | `albumIds=[<id>]` | album GUID |
| tags | `GET /Items/Filters` (`Tags`) or client-side | `Tags=<name>` | tag name |
| countries | — | — (unsupported) | — |

- Person role is filtered server-side with `personTypes` — actor vs director
  drill-in does not need client-side filtering.
- `enableTotalRecordCount=true` on list calls for `GetMediaCount`.
- Node items carry: `label` (`Name`), `id`, `folder=true`, and for persons
  `PrimaryImageTag` (person art).
