open Domain
module Levels = Map.Make (Int)
let ( let* ) = Result.bind
let jint n = `Int n
let jstr s = `String s
let joption = function None -> `Null | Some n -> jint n

type order = {
  id : Order_id.t; agent : Agent_id.t; side : side; price : Price.t;
  quantity : Quantity.t; sequence : int; timestamp : Timestamp.t; market : bool;
  mutable filled : int; mutable state : order_state; mutable reason : string;
  mutable prev : order option; mutable next : order option;
}
type level = { mutable head : order option; mutable tail : order option;
               mutable count : int; mutable quantity : int64 }
type trade = { id : int; time : Timestamp.t; price : Price.t; quantity : int;
               buy : order; sell : order; maker : order; taker : order }
type event_kind = Submitted | Trade of int | Cancelled | Refused
type event = { id : int; kind : event_kind; order : order; time : int }
(* Execution results are snapshots; later fills cannot change an earlier delta. *)
type order_snapshot = {
  order_id : string; agent_id : string; side : side; price : int; quantity : int;
  sequence : int; timestamp : int; filled_quantity : int; status : order_state;
  reason : string; market : bool;
}
type execution_result = {
  changed_orders : order_snapshot list; new_trades : trade list;
  new_events : event list; best_quotes : int option * int option;
}
type t = {
  mutable bids : level Levels.t; mutable asks : level Levels.t;
  orders : (string, order) Hashtbl.t;
  mutable trade_count : int; mutable trades : trade list; mutable event_count : int;
}
let create () = { bids = Levels.empty; asks = Levels.empty; orders = Hashtbl.create 128;
                  trade_count = 0; trades = []; event_count = 0 }
let remaining (o : order) = Quantity.to_int o.quantity - o.filled
let active (o : order) = is_active o.state
let levels b = function Buy -> b.bids | Sell -> b.asks
let set_levels b side v = match side with Buy -> b.bids <- v | Sell -> b.asks <- v
let quotes b =
  (Option.map fst (Levels.max_binding_opt b.bids),
   Option.map fst (Levels.min_binding_opt b.asks))
let snapshot (o : order) = {
  order_id = Order_id.to_string o.id; agent_id = Agent_id.to_string o.agent; side = o.side;
  price = Price.to_int o.price; quantity = Quantity.to_int o.quantity; sequence = o.sequence;
  timestamp = Timestamp.to_int o.timestamp; filled_quantity = o.filled; status = o.state;
  reason = o.reason; market = o.market;
}
let order_json (o : order_snapshot) = `Assoc [
  "order_id", jstr o.order_id; "agent_id", jstr o.agent_id;
  "side", jstr (side_to_string o.side); "price", jint o.price;
  "quantity", jint o.quantity; "sequence", jint o.sequence;
  "timestamp", jint o.timestamp; "filled_quantity", jint o.filled_quantity;
  "status", jstr (state_to_string o.status); "reason", jstr o.reason;
  "order_type", jstr (if o.market then "market" else "limit") ]
let trade_json (t : trade) = `Assoc [
  "trade_id", jint t.id; "timestamp", jint (Timestamp.to_int t.time);
  "price", jint (Price.to_int t.price); "quantity", jint t.quantity;
  "buy_order_id", jstr (Order_id.to_string t.buy.id);
  "sell_order_id", jstr (Order_id.to_string t.sell.id);
  "buyer_agent_id", jstr (Agent_id.to_string t.buy.agent);
  "seller_agent_id", jstr (Agent_id.to_string t.sell.agent);
  "maker_order_id", jstr (Order_id.to_string t.maker.id);
  "taker_order_id", jstr (Order_id.to_string t.taker.id) ]
let event_json (e : event) =
  let name = match e.kind with Submitted -> "submitted" | Trade _ -> "trade"
    | Cancelled -> "canceled" | Refused -> "rejected" in
  let base = ["event_id", jint e.id; "kind", jstr name;
              "order_id", jstr (Order_id.to_string e.order.id); "timestamp", jint e.time] in
  `Assoc (match e.kind with Trade id -> base @ ["trade_id", jint id] | _ -> base)
let event b kind order time =
  b.event_count <- b.event_count + 1;
  { id = b.event_count; kind; order; time }
let execution_result_to_json result =
  let bid, ask = result.best_quotes in
  `Assoc ["orders", `List (List.map order_json result.changed_orders);
          "trades", `List (List.map trade_json result.new_trades);
          "events", `List (List.map event_json result.new_events);
          "quotes", `List [joption bid; joption ask]]
let delta b orders trades events =
  { changed_orders = List.map snapshot orders; new_trades = trades;
    new_events = events; best_quotes = quotes b }

let insert b (o : order) =
  let price = Price.to_int o.price in
  let ls = levels b o.side in
  let l = match Levels.find_opt price ls with
    | Some l -> l
    | None -> let l = { head = None; tail = None; count = 0; quantity = 0L } in
      set_levels b o.side (Levels.add price l ls); l in
  o.prev <- l.tail;
  (match l.tail with None -> l.head <- Some o | Some tail -> tail.next <- Some o);
  l.tail <- Some o; l.count <- l.count + 1;
  l.quantity <- Int64.add l.quantity (Int64.of_int (remaining o))

(* Linked nodes avoid allocating/rebuilding a FIFO on arbitrary cancellation. *)
let remove b (o : order) =
  let price = Price.to_int o.price in
  let ls = levels b o.side in
  let l = Levels.find price ls in
  (match o.prev with None -> l.head <- o.next | Some p -> p.next <- o.next);
  (match o.next with None -> l.tail <- o.prev | Some n -> n.prev <- o.prev);
  o.prev <- None; o.next <- None;
  l.count <- l.count - 1;
  l.quantity <- Int64.sub l.quantity (Int64.of_int (remaining o));
  if l.count = 0 then set_levels b o.side (Levels.remove price ls)

(* Traverse only marketable levels and enough FIFO nodes to satisfy quantity.
   The same candidate list is used for preflight and fills: no mutation on STP. *)
let candidates b side price quantity =
  let seq, crosses = match side with
    | Buy -> Levels.to_seq b.asks, (fun p -> p <= price)
    | Sell -> Levels.to_rev_seq b.bids, (fun p -> p >= price) in
  let rec nodes node left acc = match node with
    | None -> left, acc
    | Some _ when left <= 0 -> left, acc
    | Some o -> nodes o.next (left - remaining o) (o :: acc) in
  let rec walk seq left acc =
    if left <= 0 then List.rev acc else match seq () with
    | Seq.Nil -> List.rev acc
    | Seq.Cons ((p, l), rest) ->
      if not (crosses p) then List.rev acc
      else let left, acc = nodes l.head left acc in walk rest left acc in
  walk seq quantity []

let submit b ~agent ~side ~price ~quantity ~timestamp ~market =
  let* agent = Agent_id.of_string agent in
  let* side = side_of_string side in
  let* price = Price.of_int price in
  let* quantity = Quantity.of_int quantity in
  let* timestamp = Timestamp.of_int timestamp in
  let incoming = { id = Order_id.of_sequence (Hashtbl.length b.orders + 1);
    agent; side; price; quantity; timestamp; market; sequence = Hashtbl.length b.orders + 1;
    filled = 0; state = New; reason = ""; prev = None; next = None } in
  let makers = candidates b side (Price.to_int price) (Quantity.to_int quantity) in
  Hashtbl.add b.orders (Order_id.to_string incoming.id) incoming;
  let events = ref [event b Submitted incoming (Timestamp.to_int timestamp)] in
  if List.exists (fun (o : order) -> o.agent = agent) makers then begin
    incoming.state <- Rejected; incoming.reason <- "autonegociação bloqueada";
    events := event b Refused incoming (Timestamp.to_int timestamp) :: !events;
    Ok (delta b [incoming] [] (List.rev !events))
  end else begin
    let trades = ref [] in
    List.iter (fun (maker : order) ->
      let quantity = min (remaining incoming) (remaining maker) in
      let buy, sell = match side with Buy -> incoming, maker | Sell -> maker, incoming in
      b.trade_count <- b.trade_count + 1;
      let trade = { id = b.trade_count; time = timestamp; price = maker.price;
                    quantity; buy; sell; maker; taker = incoming } in
      b.trades <- trade :: b.trades; trades := trade :: !trades;
      incoming.filled <- incoming.filled + quantity;
      let l = Levels.find (Price.to_int maker.price) (levels b maker.side) in
      l.quantity <- Int64.sub l.quantity (Int64.of_int quantity);
      maker.filled <- maker.filled + quantity;
      maker.state <- if remaining maker = 0 then Filled else Partially_filled;
      if remaining maker = 0 then remove b maker;
      events := event b (Trade trade.id) incoming (Timestamp.to_int timestamp) :: !events
    ) makers;
    if remaining incoming = 0 then incoming.state <- Filled
    else if market then begin
      incoming.state <- Canceled; incoming.reason <- "residual IOC";
      events := event b Cancelled incoming (Timestamp.to_int timestamp) :: !events
    end else begin
      if incoming.filled > 0 then incoming.state <- Partially_filled;
      insert b incoming
    end;
    Ok (delta b (incoming :: makers) (List.rev !trades) (List.rev !events))
  end

let cancel b ~order_id ~agent ~reason ~timestamp =
  let* time = match timestamp with None -> Ok None
    | Some n -> Result.map (fun n -> Some (Timestamp.to_int n)) (Timestamp.of_int n) in
  match Hashtbl.find_opt b.orders order_id with
  | None -> Error "unknown order"
  | Some o when Agent_id.to_string o.agent <> agent || not (active o) ->
    Error "inactive order or unauthorized cancellation"
  | Some o ->
    remove b o; o.state <- Canceled; o.reason <- reason;
    let e = event b Cancelled o (Option.value time ~default:(Timestamp.to_int o.timestamp)) in
    Ok (delta b [o] [] [e])

let depth b count =
  if count < 0 then Error "invalid depth" else
  let rows side seq =
    seq |> Seq.take count |> List.of_seq |> List.map (fun (price, (l : level)) ->
      `Assoc ["side", jstr (side_to_string side); "price", jint price;
              "quantity", `Intlit (Int64.to_string l.quantity); "orders", jint l.count]) in
  Ok (`List (rows Buy (Levels.to_rev_seq b.bids) @ rows Sell (Levels.to_seq b.asks)))

let check_invariants b =
  let exception Invalid of string in
  let require condition message = if not condition then raise (Invalid message) in
  try
    let seen = Hashtbl.create (Hashtbl.length b.orders) in
    let fills = Hashtbl.create (Hashtbl.length b.orders) in
    List.iter (fun (ls, side) -> Levels.iter (fun price l ->
      require (l.count > 0 && l.head <> None && l.tail <> None) "empty price level";
      let rec walk (node : order option) previous count quantity = match node with
        | None -> require (count = l.count && quantity = l.quantity) "level totals";
          require (Option.map (fun (o : order) -> o.sequence) l.tail = previous) "tail"
        | Some o ->
          let id = Order_id.to_string o.id in
          require (not (Hashtbl.mem seen id) && active o && remaining o > 0
                   && o.side = side && Price.to_int o.price = price) "invalid FIFO/index/order";
          require (Option.map (fun (p : order) -> p.sequence) o.prev = previous) "prev link";
          require (o.sequence > Option.value previous ~default:0) "FIFO priority";
          Hashtbl.add seen id ();
          walk o.next (Some o.sequence) (count + 1) (Int64.add quantity (Int64.of_int (remaining o))) in
      walk l.head None 0 0L) ls) [b.bids, Buy; b.asks, Sell];
    List.iter (fun (t : trade) ->
      require (t.buy.side = Buy && t.sell.side = Sell && t.buy.agent <> t.sell.agent
               && t.quantity > 0 && t.price = t.maker.price
               && Price.to_int t.sell.price <= Price.to_int t.price
               && Price.to_int t.price <= Price.to_int t.buy.price) "invalid trade";
      List.iter (fun (o : order) -> let id = Order_id.to_string o.id in
        Hashtbl.replace fills id (t.quantity + Option.value (Hashtbl.find_opt fills id) ~default:0))
        [t.buy; t.sell]) b.trades;
    Hashtbl.iter (fun id o ->
      require (active o = Hashtbl.mem seen id
               && o.filled = Option.value (Hashtbl.find_opt fills id) ~default:0
               && o.filled >= 0 && remaining o >= 0) "unreconciled order") b.orders;
    (match quotes b with Some bid, Some ask -> require (bid < ask) "crossed book" | _ -> ());
    Ok ()
  with Invalid message -> Error message
