"""
Test cases for the customized VideoBlock _poster method for Educast videos.
"""
from django.test import TestCase

from nau_openedx_extensions.xblocks.video_block import get_educast_poster_factory


class FakeVideoBlock():
    """
    A fake VideoBlock XBlock class for testing
    """
    def __init__(self):
        self.html5_sources = {}


class TestVideoBlock(TestCase):
    """
    Test cases for the customized VideoBlock _poster method for Educast videos.
    """
    def test_get_educast_poster_https(self):
        """
        Test the customized _poster method for VideoBlock.
        """
        # Create a mock previous _poster method
        def mock_prev_poster(self):  # pylint: disable=unused-argument
            return None

        # Create the customized _poster method
        customized_poster_method = get_educast_poster_factory(mock_prev_poster)

        # Create an instance of VideoBlock and set html5_sources
        video_block = FakeVideoBlock()
        video_block.html5_sources = ['https://dev.educast.fccn.pt/vod/clips/bum66sthd/streaming.m3u8']

        # Call the customized _poster method
        poster_url = customized_poster_method(video_block)

        # Verify the poster URL is as expected
        expected_url = 'https://dev.educast.fccn.pt/img/clips/bum66sthd/delivery/cover'
        self.assertEqual(poster_url, expected_url)

    def test_get_educast_poster_http(self):
        """
        Test the customized _poster method for VideoBlock.
        """
        # Create a mock previous _poster method
        def mock_prev_poster(self):  # pylint: disable=unused-argument
            return None

        # Create the customized _poster method
        customized_poster_method = get_educast_poster_factory(mock_prev_poster)

        # Create an instance of VideoBlock and set html5_sources
        video_block = FakeVideoBlock()
        video_block.html5_sources = ['http://educast.fccn.pt/vod/clips/fdgfdgfdgfdg/streaming.m3u8']

        # Call the customized _poster method
        poster_url = customized_poster_method(video_block)

        # Verify the poster URL is as expected
        expected_url = 'http://educast.fccn.pt/img/clips/fdgfdgfdgfdg/delivery/cover'
        self.assertEqual(poster_url, expected_url)

    def test_get_educast_poster_no_protocol(self):
        """
        Test the customized _poster method for VideoBlock.
        """
        # Create a mock previous _poster method
        def mock_prev_poster(self):  # pylint: disable=unused-argument
            return None

        # Create the customized _poster method
        customized_poster_method = get_educast_poster_factory(mock_prev_poster)

        # Create an instance of VideoBlock and set html5_sources
        video_block = FakeVideoBlock()
        video_block.html5_sources = ['//educast.fccn.pt/vod/clips/aaaaaa/streaming.m3u8']

        # Call the customized _poster method
        poster_url = customized_poster_method(video_block)

        # Verify the poster URL is as expected
        expected_url = '//educast.fccn.pt/img/clips/aaaaaa/delivery/cover'
        self.assertEqual(poster_url, expected_url)

    def test_get_educast_poster_surrounding_whitespace(self):
        """
        A source URL pasted with leading/trailing whitespace still gets the Educast poster.
        """
        customized_poster_method = get_educast_poster_factory(lambda self: None)

        video_block = FakeVideoBlock()
        video_block.html5_sources = [' https://educast.fccn.pt/vod/clips/21tompfm8r/streaming.m3u8?locale=pt ']

        self.assertEqual(
            customized_poster_method(video_block),
            'https://educast.fccn.pt/img/clips/21tompfm8r/delivery/cover',
        )

    def test_get_educast_poster_unparseable_url_does_not_raise(self):
        """
        An Educast URL that does not match the expected patterns keeps the previous (empty) poster.
        """
        video_block = FakeVideoBlock()

        for source in ['educast.fccn.pt/vod/clips/abc/streaming.m3u8', 'https://educast.fccn.pt/streaming.m3u8']:
            with self.subTest(source=source):
                video_block.html5_sources = [source]
                self.assertIsNone(get_educast_poster_factory(lambda self: None)(video_block))

    def test_get_educast_poster_keeps_an_existing_poster(self):
        """
        A poster already provided (e.g. by edx-val) wins and the source is not parsed.
        """
        video_block = FakeVideoBlock()
        video_block.html5_sources = ['https://educast.fccn.pt/vod/clips/abc/streaming.m3u8']

        self.assertEqual(get_educast_poster_factory(lambda self: 'prev.png')(video_block), 'prev.png')
