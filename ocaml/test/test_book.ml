open Yojson.Safe.Util
let ok = function Ok x -> x | Error e -> failwith e
let submit ?(market=false) ?(time=0) b agent side price quantity =
  ok (Book.submit b ~agent ~side ~price ~quantity ~timestamp:time ~market)
    |> Book.execution_result_to_json
let rows j name = j |> member name |> to_list
let field j name = j |> member name |> to_string
let invariant b = ok (Book.check_invariants b)
let fifo () =
  let b = Book.create () in
  ignore (submit b "s1" "sell" 100 4);
  ignore (submit b "s2" "sell" 100 6);
  let j = submit ~market:true b "b" "buy" 101 7 in
  Alcotest.(check (list int)) "FIFO partial quantities" [4; 3]
    (List.map (fun t -> member "quantity" t |> to_int) (rows j "trades"));
  ignore (ok (Book.cancel b ~order_id:"O00000002" ~agent:"s2" ~reason:"test" ~timestamp:(Some 19)));
  Alcotest.(check (option int)) "empty ask" None (snd (Book.quotes b)); invariant b
let stp () =
  let b = Book.create () in
  ignore (submit b "other" "sell" 99 1); ignore (submit b "self" "sell" 100 1);
  let j = submit ~market:true b "self" "buy" 100 2 in
  Alcotest.(check int) "no partial execution before rejection" 0 (List.length (rows j "trades"));
  Alcotest.(check string) "rejected" "rejected" (field (List.hd (rows j "orders")) "status");
  let j = submit ~market:true b "buyer" "buy" 100 5 in
  Alcotest.(check string) "IOC residual" "canceled" (field (List.hd (rows j "orders")) "status");
  invariant b
let invalid () =
  let b = Book.create () in
  List.iter (fun (side, price, qty, timestamp) ->
    match Book.submit b ~agent:"a" ~side ~price ~quantity:qty ~timestamp ~market:false with
    | Error _ -> () | Ok _ -> Alcotest.fail "invalid order admitted")
    ["bad", 1, 1, 0; "buy", 0, 1, 0; "buy", 1, -1, 0; "buy", 1, 1, -1;
     "buy", 2_147_483_648, 1, 0];
  let j = submit b "a" "buy" Domain.max_value Domain.max_value in
  Alcotest.(check string) "invalid input consumes no sequence" "O00000001"
    (field (List.hd (rows j "orders")) "order_id"); invariant b
let cancellation () =
  let b = Book.create () in
  for n = 1 to 3 do ignore (submit b (string_of_int n) "buy" 100 2) done;
  let cancel agent = Book.cancel b ~order_id:"O00000002" ~agent ~reason:"reason\000é" ~timestamp:(Some 19) in
  Alcotest.(check bool) "unauthorized cancellation is error" true (Result.is_error (cancel "wrong"));
  let j = ok (cancel "2") |> Book.execution_result_to_json in
  Alcotest.(check int) "event arrival timestamp" 19 (List.hd (rows j "events") |> member "timestamp" |> to_int);
  let j = submit b "s" "sell" 100 4 in
  Alcotest.(check (list string)) "middle cancellation preserves FIFO" ["O00000001";"O00000003"]
    (List.map (fun t -> field t "buy_order_id") (rows j "trades")); invariant b
let property () =
  let commands = QCheck.(list_of_size (Gen.int_range 1 150) (triple small_nat bool small_nat)) in
  let test = QCheck.Test.make ~name:"random streams reconcile after every command" ~count:200 commands
    (fun commands ->
      let b = Book.create () in
      List.iteri (fun time (agent, buy, raw) ->
        let j = submit ~time ~market:(raw mod 7 = 0) b (string_of_int (agent mod 8))
          (if buy then "buy" else "sell") (90 + raw mod 21) (1 + raw mod 20) in
        if raw mod 11 = 0 then begin
          let o = List.hd (rows j "orders") in
          ignore (Book.cancel b ~order_id:(field o "order_id") ~agent:(field o "agent_id")
                    ~reason:"property" ~timestamp:None)
        end;
        invariant b) commands;
      true) in
  QCheck.Test.check_exn ~rand:(Random.State.make [|2026; 8731|]) test
let snapshot () =
  let b = Book.create () in
  let result = ok (Book.submit b ~agent:"s" ~side:"sell" ~price:100 ~quantity:5 ~timestamp:0 ~market:false) in
  ignore (submit b "b" "buy" 100 3);
  let original = Book.execution_result_to_json result |> fun j -> List.hd (rows j "orders") in
  Alcotest.(check int) "previous delta is immutable" 0 (original |> member "filled_quantity" |> to_int)
let () = Alcotest.run "Market Genesis OCaml"
  ["matching", [Alcotest.test_case "FIFO / partial / cancel" `Quick fifo;
                Alcotest.test_case "atomic STP / IOC" `Quick stp;
                Alcotest.test_case "invalid / maximum exact domain" `Quick invalid;
                Alcotest.test_case "authorized middle cancellation" `Quick cancellation;
                Alcotest.test_case "immutable execution results" `Quick snapshot];
   "properties", [Alcotest.test_case "200 seeded arbitrary streams" `Quick property]]
