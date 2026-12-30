"""
    Watch History Data Handler: Reads the watch history file and 
    converts it into three DataFrames:
    - Views, which is as close to the original document as possible
    - Videos, which collapses the views into a count
    - Channels, which collapses the videos into a count
    The DataFrames can then be used by other parts of the program.
"""
#core
import json
import re
from dataclasses import dataclass
from datetime import datetime
from json import JSONDecodeError
from pathlib import Path
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from dateutil import parser as dateutil_parser
from justhtml import JustHTML
from pandas import DataFrame, concat, period_range, to_datetime

from log import log


def _build_tzinfos() -> dict:
    return {
        'EST': ZoneInfo('US/Eastern'), 'EDT': ZoneInfo('US/Eastern'),
        'CST': ZoneInfo('US/Central'), 'CDT': ZoneInfo('US/Central'),
        'MST': ZoneInfo('US/Mountain'), 'MDT': ZoneInfo('US/Mountain'),
        'PST': ZoneInfo('US/Pacific'), 'PDT': ZoneInfo('US/Pacific'),
        'CET': ZoneInfo('Europe/Berlin'), 'CEST': ZoneInfo('Europe/Berlin'),
        'EET': ZoneInfo('Europe/Athens'), 'EEST': ZoneInfo('Europe/Athens'),
        'WET': ZoneInfo('Europe/Lisbon'), 'WEST': ZoneInfo('Europe/Lisbon'),
        'BST': ZoneInfo('Europe/London'),
        'MSK': ZoneInfo('Europe/Moscow'),
        'JST': ZoneInfo('Asia/Tokyo'),
        'KST': ZoneInfo('Asia/Seoul'),
    }

tzinfos = _build_tzinfos()

@dataclass
class ViewRecord:
    """
    ViewRecord dataclass to structure the data coming from Google.
    Since Google exports in two formats (JSON and HTML), we want to
    standardize the information we are getting from them.
    """
    channel_title: str
    channel_url: str
    channel_id: str
    video_title: str
    video_url: str
    video_id: str
    view: datetime


class WatchHistoryDataHandler:
    """
    WatchHistoryDataHandler
    """

    def create_views_df_from_source(self, source_file):
        """
        create_views_df_from_source
        """
        views_df = None
        src = Path(source_file)

        match src.suffix[1:].lower():
            case 'zip':
                with ZipFile(src) as azip:
                    for file in azip.filelist:
                        found_html = file.filename.endswith('watch-history.html')
                        found_json = file.filename.endswith('watch-history.json')
                        if found_html:
                            with azip.open(file) as doc:
                                views_df = self.create_views_df_html(doc)
                        elif found_json:
                            with azip.open(file) as doc:
                                try:
                                    data = json.load(doc)
                                    views_df = self.create_views_df_json(data)
                                except JSONDecodeError as jerr:
                                    log.error("JSON %s", jerr.msg)
            case 'html':
                with open(src, 'r', encoding='UTF-8') as doc:
                    views_df = self.create_views_df_html(doc)
            case 'json':
                with open(src, 'r', encoding='UTF-8') as doc:
                    try:
                        data = json.load(doc)
                        views_df = self.create_views_df_json(data)
                    except JSONDecodeError as jerr:
                        log.error("JSON %s", jerr.msg)
            case _:
                log.error('Unable to process %s: unrecognized file type', src)

        return views_df

    @staticmethod
    def create_views_df_json(data):
        """
        create_views_df_json
        """
        views_df = None
        total = len(data)
        views = []
        data_views = [rec for rec in data if 'subtitles' in rec]
        survey_count = 0

        for rec in data_views:
            channel = rec['subtitles'][0]
            if 'url' in channel:
                #get ids
                ch_url = channel.get('url')
                ch_id = ch_url.split("/channel/", 1)[1] if '/channel/' in ch_url else ch_url
                vd_url = rec.get('titleUrl')
                vd_id = vd_url.split("?v=", 1)[1] if '?v=' in vd_url else vd_url

                view_record = ViewRecord(
                    channel_title=channel.get('name'),
                    channel_url=ch_url,
                    channel_id=ch_id,
                    video_title=rec.get('title').replace('Watched ', ''),
                    video_url=vd_url,
                    video_id=vd_id,
                    view=dateutil_parser.isoparse(rec.pop('time'))
                )
                views.append(view_record)
            else:
                survey_count += 1

        if len(views) > 0:
            views_df = DataFrame(views)
            views_df['view'] = to_datetime(views_df['view'], utc=True)

            log.info('%7d total records processed', total)
            log.info('%7d ads ignored, %d were surveys',
                     total - views_df.shape[0], survey_count)
            log.info('%7d views', views_df.shape[0])

        return views_df

    @staticmethod
    def create_views_df_html(src):
        """
        create_views_df_html
        """
        tzinfos = _build_tzinfos()

        views_df = None
        views = []
        idx = 0

        doc = JustHTML(src.read(), sanitize=False)

        idx = 0
        for outer_cell in doc.query("div.outer-cell"):
            idx += 1

            # .//div[1]/div[@class][2]
            first_div = outer_cell.query_one("div")
            if first_div is None:
                continue
            divs_with_class = first_div.query("div[class]")
            if len(divs_with_class) < 2:
                continue
            div = divs_with_class[1]

            # .//a[2] and .//a[1]
            links = div.query("a")
            if len(links) < 2:
                continue
            channel_alink = links[1]
            video_alink = links[0]

            # .//br[2].tail  →  get next text sibling of 2nd <br>
            brs = div.query("br")
            if len(brs) < 2:
                continue
            br2 = brs[1]
            parent = br2.parent
            children = parent.children
            br_idx = children.index(br2)
            vw_date = None
            if br_idx + 1 < len(children) and children[br_idx + 1].name == "#text":
                vw_date = children[br_idx + 1].text
            if vw_date is None:
                continue

            vw_date = re.sub(r'\s+', ' ', vw_date.replace('\u202f', ' ')).strip()
            parts = vw_date.rsplit(' ', 2)
            if len(parts) >= 3 and parts[2] in tzinfos:
                date_part, ampm, tz_abbr = parts
                view_date = datetime.strptime(f"{date_part} {ampm}", '%b %d, %Y, %I:%M:%S %p')
                view_date = view_date.replace(tzinfo=tzinfos[tz_abbr])
            else:
                # Unknown or missing tz — parse just the date/time, ignore the rest
                view_date = datetime.strptime(' '.join(vw_date.split()[:5]), '%b %d, %Y, %I:%M:%S %p')   
            view_date = view_date.astimezone().replace(tzinfo=None)

            # get ids
            ch_url = channel_alink.attrs["href"]
            ch_id = ch_url.split("/channel/", 1)[1] if "/channel/" in ch_url else ch_url
            vd_url = video_alink.attrs["href"]
            vd_id = vd_url.split("?v=", 1)[1] if '?v=' in vd_url else vd_url

            view_record = ViewRecord(
                channel_title=channel_alink.to_text(),
                channel_url=ch_url,
                channel_id=ch_id,
                video_title=video_alink.to_text(),
                video_url=vd_url,
                video_id=vd_id,
                view=view_date,
            )
            views.append(view_record)

        if len(views) > 0:
            views_df = DataFrame(views)
            log.info('%7d total records processed', idx)
            log.info('%7d ads ignored', idx - views_df.shape[0])
            log.info('%7d views', views_df.shape[0])
        return views_df

    def create_videos_df(self, views_df):
        """
        Create Videos DataFrame from Views DataFrame.
        """
        # video_url is more unique than video_id
        # to get the right counts 'music.youtube' needs to be counted separately from 'www.youtube'
        videos_df = self.create_count_df(
            views_df, ['channel_id', 'channel_title', 'channel_url',
                       'video_id', 'video_title', 'video_url'],
            'video_url', 'views')
        return videos_df

    def create_channels_df(self, videos_df):
        """
        Create Channels DataFrame from Videos DataFrame.
        """
        channels_df = self.create_count_df(
            videos_df, ['channel_id', 'channel_title', 'channel_url'],
            'channel_url', 'videos')
        return channels_df

    @staticmethod
    def create_monthlyviews_df(views_df):
        """
        Create Monthly Views DataFrame from Views DataFrame.
        """
        views_df['view'] = views_df['view'].apply(lambda x: x.replace(tzinfo=None))
        views_df['view'] = to_datetime(views_df['view'])

        # 1. period_range — bounds are now tz-naive
        idx = period_range(
            views_df['view'].min(),
            views_df['view'].max(),
            freq='M'
        )
        mdf = DataFrame(idx.to_timestamp(), columns=['view'])
        mdf['count'] = 0

        # 2. vdf
        vdf = DataFrame(
            views_df['view'].dt.to_period("M").dt.to_timestamp(),
            columns=['view']
        )
        vdf['count'] = vdf['view'].map(
            views_df['view'].dt.to_period("M").dt.to_timestamp().value_counts()
        )

        # merge the monthly slots and view data counts, keep the highest values
        monthlyviews_df = concat([vdf, mdf], axis=0).sort_values(['view', 'count'])
        monthlyviews_df = monthlyviews_df.drop_duplicates(
            subset='view', keep='last').reset_index(drop=True)
        monthlyviews_df = monthlyviews_df.rename(columns={'view': 'month'})

        return monthlyviews_df   

    @staticmethod
    def create_count_df(a_df, cols, key, count_name):
        """
        Generic making a DataFrame into one with a count column.
        Grab the included columns, drop duplicates.
        Then count the key column and add the count as a count_name.
        For example: create a "channels" DataFrame, and add the count column
        "videos".
        """
        count_df = DataFrame(a_df, columns=cols).drop_duplicates()
        count_df.loc[:, count_name] = count_df.loc[:, key].map(
            a_df[key].value_counts())
        count_df = count_df.sort_values(by=count_name, ascending=False)
        return count_df
