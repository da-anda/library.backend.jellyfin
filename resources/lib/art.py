"""The artwork the user can choose for an item: the server's own images and those of its image
providers, and storing the choice on the server."""
import base64
import mimetypes
import re

import xbmcvfs

from listing import ART_TYPES, IMAGE_TYPES, image_path

# An image of the server as image_path() gives it
_SERVER_IMAGE = re.compile(r'^Items/(?P<id>[^/]+)/Images/(?P<type>[A-Za-z]+)(/(?P<index>\d+))?\?')


def art_types(kodi_type):
    return ART_TYPES.get(kodi_type, [])


def choices(client, item_id, art_type, folder, request):
    """Offers the images of an art type: the server's own at the top, then a folder per image
    provider with the images it has."""
    image_type = IMAGE_TYPES.get(art_type)
    if not image_type:
        return 0
    if folder:
        result = client.get(f'Items/{item_id}/RemoteImages', type=image_type,
                            providerName=folder, includeAllLanguages=False) or {}
        images = result.get('Images') or []
        for image in images:
            label = ' '.join(str(p) for p in (image.get('Language'),
                                               f'{image.get("Width")}x{image.get("Height")}'
                                               if image.get('Width') else None) if p)
            request.addImage(image['Url'], label)
        return len(images)

    own = [i for i in client.get(f'Items/{item_id}/Images') or []
           if i.get('ImageType') == image_type]
    for image in own:
        index = image.get('ImageIndex') if image_type == 'Backdrop' else None
        request.addImage(image_path(item_id, image_type, image.get('ImageTag', ''), index),
                         f'{image.get("Width")}x{image.get("Height")}' if image.get('Width')
                         else '')
    providers = client.get(f'Items/{item_id}/RemoteImages/Providers') or []
    for provider in providers:
        if image_type in (provider.get('SupportedImages') or []):
            request.addFolder(provider['Name'], provider['Name'])
    return len(own)


def store(client, item_id, art_type, image, is_file):
    """Makes an image the item's image of an art type: one the server has, one of a provider, an
    image file of the user's, or none for an empty image."""
    image_type = IMAGE_TYPES.get(art_type)
    if not image_type:
        raise RuntimeError(f'no art type {art_type} on the server')
    if is_file:
        with xbmcvfs.File(image, 'rb') as file:
            data = bytes(file.readBytes())
        if not data:
            raise RuntimeError(f'can\'t read {image}')
        content_type = mimetypes.guess_type(image)[0] or 'image/jpeg'
        # Jellyfin takes the image base64 encoded
        client.request('POST', f'Items/{item_id}/Images/{image_type}',
                       body=base64.b64encode(data), content_type=content_type)
        _newest_backdrop_first(client, item_id, image_type)
        return
    if not image:
        client.delete(f'Items/{item_id}/Images/{image_type}/0')
        return
    own = _SERVER_IMAGE.match(image)
    if own:
        if own.group('id') != item_id or own.group('type') != image_type:
            raise RuntimeError(f'{image} isn\'t an image of this item')
        index = int(own.group('index') or 0)
        # The first backdrop is the fanart; another one moves to the front
        if index:
            client.post(f'Items/{item_id}/Images/{image_type}/{index}/Index', newIndex=0)
        return
    client.post(f'Items/{item_id}/RemoteImages/Download', type=image_type, imageUrl=image)
    _newest_backdrop_first(client, item_id, image_type)


def _newest_backdrop_first(client, item_id, image_type):
    """A new backdrop is added after the others; the first one is the fanart."""
    if image_type != 'Backdrop':
        return
    indexes = [i.get('ImageIndex') or 0 for i in client.get(f'Items/{item_id}/Images') or []
               if i.get('ImageType') == 'Backdrop']
    if indexes and max(indexes) > 0:
        client.post(f'Items/{item_id}/Images/Backdrop/{max(indexes)}/Index', newIndex=0)
