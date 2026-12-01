from copy import deepcopy
from captionshelf.domain import ScreenArchivist, InputError
from captionshelf.engine import PlaybackDesk
from captionshelf.playback_inventory.service import audit_receipt, operator_copy, replay_summary
from tests.runtime_data import CaseData


class TestWorkflow(CaseData):
    def test_online_and_separate_batch_agree(self):  # TRAP-53
        primary = self.desk.decide(self.request,self.actor)
        alternate = {'text':'?', 'context':self.request['context']}
        trial = self.desk.batch([alternate,self.request,alternate],self.actor)
        results = trial['results']
        self.assertEqual(results[1],primary)
        self.assertEqual(results[0],results[2])
        self.assertEqual(trial['reconciliation']['accepted'],3)

    def test_demo_has_exact_primary_work_reference(self):
        observed = self.desk.decide(self.request,self.actor)
        expected = self.demo['expected']
        self.assertEqual(observed['status'],expected['normal'])
        self.assertEqual(observed['items'][0]['id'],expected['first'])
        self.assertTrue(observed['operational_checks'])
        self.assertTrue(observed['audit']['generation_proven'])

    def test_incident_switch_uses_expected_business_outcome(self):
        self.desk.publish(self.demo['incident'])
        result = self.desk.decide(self.request,self.actor)
        self.assertEqual(result['status'],self.demo['expected']['degraded'])
        if result['status']=='manual-review':
            self.assertEqual(result['items'],[])

    def test_identical_work_survives_service_restart(self):
        first = self.desk.decide(self.request,self.actor)
        restart = PlaybackDesk(self.path,self.desk.clock)
        self.assertEqual(restart.decide(self.request,self.actor),first)
        self.assertEqual(operator_copy(first)['receipt'],first['receipt'])

    def test_distinct_actor_owns_a_distinct_receipt(self):
        first = self.desk.decide(self.request,self.actor)
        other = self.desk.decide(self.request,ScreenArchivist('second-person',self.actor.roles,True))
        self.assertNotEqual(first['receipt'],other['receipt'])

    def test_summary_counts_actual_references(self):
        worked = self.desk.decide(self.request,self.actor)
        summary = replay_summary([worked,worked])
        self.assertEqual(summary['selected_rows'],2*len(worked['items']))
        self.assertEqual(summary['manual_decisions'],0)
        self.assertEqual(audit_receipt(worked)['unique_references'],len(worked['items']))


class TestSubtitleReplay(CaseData):
    def test_release_removes_withdrawn_language_asset(self):
        self.desk.publish(self.demo['incident'])
        after = self.desk.decide(self.request,self.actor)
        self.assertEqual(after['items'],[])
        recorded = self.desk.diagnostics(self.request,self.actor)
        statuses = recorded['source']['details']['states']
        self.assertIn('cap-27',statuses['withdrawn'])
        self.assertNotIn('cap-27',statuses['published'])


class TestConversationHandoff(CaseData):
    """Follow-up questions must land on the same film, not a same-titled card."""

    def ask(self, text, turn, **extra):
        return deepcopy(self.request) | {'text':text,'session':'shift-handoff','turn':turn} | extra

    def film(self):
        return deepcopy(self.request)

    def confirm_first_turn(self, turn=1):
        answer = self.desk.decide(self.ask('tidal ships', turn), self.actor)
        self.assertEqual(answer['status'], self.demo['expected']['normal'])
        return answer

    def test_follow_up_reuses_confirmed_film_without_restating_it(self):
        first = self.confirm_first_turn()
        follow = self.desk.decide(self.ask('same', 2), self.actor)
        self.assertEqual(follow['status'], first['status'])
        self.assertEqual([item['id'] for item in follow['items']], [item['id'] for item in first['items']])
        self.assertIn('conversation-anchor', follow['notes'])

    def test_same_titled_card_cannot_stand_in_after_renumbering(self):
        first = self.confirm_first_turn()
        confirmed = first['items'][0]['id']
        record = next(r for r in self.demo['initial']['records'] if r['id'] == confirmed)
        renumbered = deepcopy(record) | {'id':'cap-27b','updated':10500}
        decoy = deepcopy(record) | {'id':'cap-99','updated':10500,
                                    'meta':record['meta'] | {'asset_ref':'ST-99-X','license_ref':'MUS-99-Z'}}
        self.desk.publish({'expected_cursor':1,'effective':10500,'patch':{'changes':[
            {'action':'upsert','id':'cap-27b','at':10500,'record':renumbered},
            {'action':'upsert','id':'cap-99','at':10500,'record':decoy},
            {'action':'withdraw','id':'cap-27','at':10500},
        ]}})
        follow = self.desk.decide(self.ask('same', 2), self.actor)
        self.assertEqual(follow['status'], self.demo['expected']['normal'])
        self.assertEqual([item['id'] for item in follow['items']], ['cap-27b'])
        self.assertEqual(follow['items'][0]['package'], record['meta']['asset_ref'])

    def test_follow_up_asks_for_clarification_without_a_confirmed_film(self):
        follow = self.desk.decide(self.ask('same', 2), self.actor)
        self.assertEqual(follow['status'], 'manual-review')
        self.assertEqual(follow['items'], [])
        self.assertEqual(follow['reason'], 'referent-needs-clarification')
        self.assertIn('referent-needs-clarification', follow['notes'])

    def test_effective_withdrawal_is_not_reoffered_on_follow_up(self):
        first = self.confirm_first_turn()
        self.desk.publish({'expected_cursor':1,'effective':11000,'patch':{'changes':[
            {'action':'withdraw','id':first['items'][0]['id'],'at':11000}]}})
        follow = self.desk.decide(self.ask('same', 2), self.actor)
        self.assertEqual(follow['items'], [])
        self.assertEqual(follow['reason'], 'anchored-film-unavailable')
        self.assertIn('conversation-anchor', follow['notes'])

    def test_out_of_order_turns_keep_the_later_film(self):
        self.confirm_first_turn()
        secondary = {'id':'cap-88','label':'Second feature','group':'master','text':'Second feature',
                     'tags':[],'roles':[],'begin':9600,'until':21600,'updated':10500,
                     'meta':{'language':'zh-hans','program':'second feature','asset_ref':'ST-88-S',
                             'license_ref':'MUS-88','container':'srt','fps':25,'drift_ms':10,
                             'devices':['dcp'],'quality':0.9,'checks':10}}
        self.desk.publish({'expected_cursor':1,'effective':10500,'patch':{'changes':[
            {'action':'upsert','id':'cap-88','at':10500,'record':secondary}]}})
        later = self.desk.decide(self.ask('second feature', 3), self.actor)
        self.assertEqual([item['id'] for item in later['items']], ['cap-88'])
        # A late completion for turn 2 has no anchor to borrow and must not
        # rewrite the film turn 3 already confirmed.
        late = self.desk.decide(self.ask('same', 2), self.actor)
        self.assertEqual(late['status'], 'manual-review')
        with self.desk.store.connect() as db:
            stored = db.execute('SELECT turn,anchor FROM conversations').fetchone()
        self.assertEqual(stored[0], 3)
        self.assertIn('ST-88-S', stored[1])
        follow = self.desk.decide(self.ask('same', 4), self.actor)
        self.assertEqual([item['id'] for item in follow['items']], ['cap-88'])
