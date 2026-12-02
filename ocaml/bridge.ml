(* Strong OCaml roots exist only while Python owns a handle. No Python object
   pointers cross the ABI and no matching code lives in C. *)
let books : (int, Book.t) Hashtbl.t = Hashtbl.create 32
let next_handle = ref 0
let encode = function
  | Ok json -> Yojson.Safe.to_string json
  | Error message -> Yojson.Safe.to_string (`Assoc ["_error", `String message])
let protect f =
  try encode (f ()) with exn -> encode (Error (Printexc.to_string exn))
let find handle f = match Hashtbl.find_opt books handle with
  | Some b -> f b | None -> Error "closed or unknown book"
let create () =
  incr next_handle; Hashtbl.add books !next_handle (Book.create ()); !next_handle
let submit h agent side price quantity timestamp market =
  protect (fun () -> find h (fun b -> Book.submit b ~agent ~side ~price ~quantity ~timestamp ~market
    |> Result.map Book.execution_result_to_json))
let cancel h order_id agent reason timestamp =
  protect (fun () -> find h (fun b -> Book.cancel b ~order_id ~agent ~reason ~timestamp
    |> Result.map Book.execution_result_to_json))
let query h operation count = protect (fun () -> find h (fun b ->
  match operation with
  | 0 -> let bid, ask = Book.quotes b in
    let json = function None -> `Null | Some n -> `Int n in Ok (`List [json bid; json ask])
  | 1 -> Book.depth b count
  | 2 -> Result.map (fun () -> `Null) (Book.check_invariants b)
  | 3 ->
    let s = Gc.quick_stat () in
    Ok (`Assoc ["allocated_bytes", `Float (Gc.allocated_bytes ());
                "minor_words", `Float s.minor_words; "major_words", `Float s.major_words;
                "promoted_words", `Float s.promoted_words; "heap_words", `Int s.heap_words;
                "minor_collections", `Int s.minor_collections; "major_collections", `Int s.major_collections;
                "live_handles", `Int (Hashtbl.length books)])
  | _ -> Error "unknown operation"))
let () =
  ignore (Thread.self ());
  Callback.register "mg.create" create;
  Callback.register "mg.submit" submit;
  Callback.register "mg.cancel" cancel;
  Callback.register "mg.query" query;
  Callback.register "mg.destroy" (fun h -> Hashtbl.remove books h)
