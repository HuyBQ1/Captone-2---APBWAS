import pytest
from app.shop_connection import reconcile_inventory,identity


def event(id,delta,at,reason='order_reserved',product_id=1):
    return {'id':id,'product_id':product_id,'delta':delta,'reason':reason,'updated_at':at}


def test_late_opening_restatement_is_not_a_late_physical_receipt():
    events=[event(1,0,'2026-05-01T00:00:00+07:00','development_opening_stock'),
            event(20,-17,'2026-06-01T00:00:00+07:00'),
            event(100,17,'2026-05-30T00:00:00+07:00','simulation_dataset_rebalance')]
    ledger,proof=reconcile_inventory({1:{'stock':0}},events)
    assert [(r['before'],r['after']) for r in ledger]==[(0,0),(0,17),(17,0)]
    assert proof['products_checked']==1 and proof['events_checked']==3 and proof['opening_restatements']==1
    assert ledger[1]['id']==identity('movement',100)
    assert ledger[1]['created_at'].isoformat()=='2026-05-29T17:00:00+00:00'
    assert ledger[1]['reason']=='simulation_dataset_rebalance'


def test_opening_document_may_be_recorded_after_backdated_orders():
    events=[event(1,80,'2026-11-10T00:00:00+07:00','development_opening_stock'),
            event(90,-2,'2026-06-01T00:00:00+07:00'),
            event(200,-1,'2026-05-30T00:00:00+07:00','simulation_dataset_rebalance')]
    ledger,_=reconcile_inventory({1:{'stock':77}},events)
    assert [(r['before'],r['after']) for r in ledger]==[(0,80),(80,79),(79,77)]


def test_regular_transactions_follow_time_not_id_and_keep_all_events():
    events=[event(1,50,'2026-05-01T00:00:00+07:00','development_opening_stock'),
            event(40,-5,'2026-06-01T00:00:00+07:00'),event(10,3,'2026-07-01T00:00:00+07:00','order_returned')]
    ledger,_=reconcile_inventory({1:{'stock':48}},list(reversed(events)))
    assert [r['id'] for r in ledger]==[identity('movement',id) for id in (1,40,10)]
    assert [(r['before'],r['after']) for r in ledger]==[(0,50),(50,45),(45,48)]
    assert sum(r['after']-r['before'] for r in ledger)==48


def test_matching_final_stock_does_not_allow_negative_intermediate_balance():
    events=[event(1,3,'2026-05-01T00:00:00+07:00','development_opening_stock'),
            event(2,-5,'2026-06-01T00:00:00+07:00'),event(3,5,'2026-07-01T00:00:00+07:00','order_returned')]
    with pytest.raises(ValueError,match='số dư âm'):reconcile_inventory({1:{'stock':3}},events)


@pytest.mark.parametrize('stocks,events,match',[
    ({1:{'stock':10}},[event(1,7,'2026-05-01T00:00:00+07:00')],'khớp tổng'),
    ({1:{'stock':1}},[],'khớp tổng'),
    ({1:{'stock':2}},[event(1,1,'2026-05-01T00:00:00+07:00'),event(1,1,'2026-05-02T00:00:00+07:00')],'trùng'),
    ({1:{'stock':1}},[event(1,1,'2026-05-01T00:00:00+07:00',product_id=2)],'không tồn tại'),
    ({1:{'stock':1}},[event(1,True,'2026-05-01T00:00:00+07:00')],'không hợp lệ'),
    ({1:{'stock':1}},[event(1,1,'2026-05-01T00:00:00')],'múi giờ'),
])
def test_incomplete_or_corrupted_ledger_is_rejected(stocks,events,match):
    with pytest.raises(ValueError,match=match):reconcile_inventory(stocks,events)


def test_zero_stock_without_any_movements_is_valid():
    ledger,proof=reconcile_inventory({1:{'stock':0}},[])
    assert ledger==[] and proof['products_checked']==1
