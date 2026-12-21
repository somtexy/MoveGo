from django.urls import path
from . import bidding_api

urlpatterns = [
    path('rides/<int:ride_id>/open/', bidding_api.open_bidding, name='bidding-open'),
    path('rides/<int:ride_id>/', bidding_api.bidding_state, name='bidding-state'),
    path('rides/<int:ride_id>/cancel/', bidding_api.cancel_bidding, name='bidding-cancel'),
    path('rides/<int:ride_id>/choose/', bidding_api.choose_counter, name='bidding-choose'),
    path('driver/open/', bidding_api.driver_open_bids, name='bidding-driver-open'),
    path('driver/rides/<int:ride_id>/respond/', bidding_api.driver_respond, name='bidding-driver-respond'),
    path('driver/bids/<int:bid_id>/withdraw/', bidding_api.driver_withdraw, name='bidding-driver-withdraw'),
]
