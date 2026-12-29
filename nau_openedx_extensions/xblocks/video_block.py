"""
Custom video block extensions for NAU Open edX.
"""
import re


def get_educast_poster_factory(prev_poster_func):
    """
    Factory to create a customized _poster method for VideoBlock.
    This allows us to inject custom logic while retaining access to the original method.
    """

    def get_educast_poster(self):
        """
        Override the default poster URL logic to customize the poster image.
        """
        poster_url = prev_poster_func(self)
        if not poster_url and self.html5_sources:
            # authors may paste the URL with surrounding whitespace
            video_src = (next(iter(self.html5_sources), None) or '').strip()
            is_educast = 'educast.fccn.pt' in video_src  # to work for both educast staging and production
            if is_educast:
                # from video src like https://staging.educast.fccn.pt/vod/clips/bum66sthd/streaming.m3u8
                # extract the server base url https://educast.fccn.pt or http://educast.fccn.pt or //educast.fccn.pt
                server_base_url_match = re.match(r'^(https?://[^/]+|//[^/]+)', video_src)
                # extract the educast video id like bumu66sthd
                educast_video_id_match = re.search(r'/clips/([^/]+)/', video_src)
                # a missing poster must never break the rendering of the whole video block
                if server_base_url_match and educast_video_id_match:
                    # construct poster url like https://educast.fccn.pt/img/clips/jpojtray/delivery/cover
                    poster_url = (
                        f"{server_base_url_match.group(1)}/img/clips/{educast_video_id_match.group(1)}/delivery/cover"
                    )
        return poster_url

    return get_educast_poster
