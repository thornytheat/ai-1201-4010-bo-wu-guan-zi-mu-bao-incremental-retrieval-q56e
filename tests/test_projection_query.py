from dataclasses import replace
from captionshelf.domain import InputError, identifies_film, match_anchor
from captionshelf.projection_query.contracts import Window
from captionshelf.projection_query.service import inspect, prepare, preflight
from tests.runtime_data import CaseData


class TestRequest(CaseData):
    def test_unicode_offsets(self):  # TRAP-45
        input_ = self.request | {'text':'🫗 Ａ Cafe\u0301 ㍑'}
        result = inspect(input_,self.actor,self.frame,self.query.at)
        display = [input_['text'][left:right] for left,right in result['source_spans']]
        self.assertEqual(display,['Ａ','Cafe\u0301','㍑'])

    def test_limit_is_validated_before_retrieval(self):
        with self.assertRaisesRegex(InputError,'limit'):
            prepare(self.request | {'limit':0},self.actor,self.frame,self.query.at)

    def test_session_requires_turn(self):
        with self.assertRaisesRegex(InputError,'session and positive turn'):
            prepare(self.request | {'session':'request-x'},self.actor,self.frame,self.query.at)

    def test_intake_is_bound_to_edition_digest(self):
        bound = inspect(self.request,self.actor,self.frame,self.query.at)
        self.assertEqual(bound['edition_digest'],self.frame.subtitle_release.digest)
        self.assertTrue(bound['search_terms'])
        self.assertEqual(bound['requested_at'],self.demo['clock'])
        self.assertIn('interpretation',bound)

    def test_preflight_limits_source_terms(self):
        config = self.frame.data['config'] | {'query_budget':{'text_tokens':1}}
        bad = self.request | {'text':'two separate tokens'}
        with self.assertRaisesRegex(InputError,'too many source terms'):
            preflight(bad,self.actor,self.with_state(config=config),self.query.at)

    def test_windows_touch_without_overlap(self):
        first = Window.parse([2, 6], 'first')
        second = Window.parse([6, 11], 'second')
        self.assertFalse(first.intersects(second))
        self.assertEqual(first.overlap(second),0)

    def test_follow_up_without_anchor_does_not_reuse_repeated_title(self):
        raw = self.request | {'text':'same','session':'desk','turn':2}
        packet = prepare(raw,self.actor,self.frame,self.query.at)
        self.assertTrue(packet.followup)
        self.assertEqual(packet.projection_notes,('referent-needs-clarification',))
        self.assertEqual(packet.script_terms,())

    def test_follow_up_with_anchor_adds_the_confirmed_film_terms(self):
        record = next(r for r in self.source.records if r.key == self.demo['expected']['first'])
        anchor = {'asset_ref':record.subtitle_parameters['asset_ref'],
                  'license_ref':record.subtitle_parameters['license_ref'],
                  'program':record.subtitle_parameters['program'],'label':record.label}
        raw = self.request | {'text':'same','session':'desk','turn':2}
        packet = prepare(raw,self.actor,self.frame,self.query.at,anchor)
        self.assertEqual(packet.projection_notes,('conversation-anchor',))
        self.assertIn('exhibition',packet.script_terms)

    def test_anchor_requires_a_stable_reference(self):
        self.assertFalse(identifies_film({'label':'Tidal ships exhibition'}))
        self.assertFalse(match_anchor(self.source.records[0],{'label':'Tidal ships exhibition'}))
        record = next(r for r in self.source.records if r.key == self.demo['expected']['first'])
        self.assertTrue(identifies_film({'asset_ref':record.subtitle_parameters['asset_ref']}))
