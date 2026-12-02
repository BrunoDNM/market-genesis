(** Sequential matching with ordered price levels and FIFO linked nodes.
    Errors never mutate the book. STP rejects an admitted order atomically. *)
type t
type execution_result
val execution_result_to_json : execution_result -> Yojson.Safe.t
val create : unit -> t
val submit : t -> agent:string -> side:string -> price:int -> quantity:int ->
  timestamp:int -> market:bool -> (execution_result, string) result
val cancel : t -> order_id:string -> agent:string -> reason:string ->
  timestamp:int option -> (execution_result, string) result
val quotes : t -> int option * int option
val depth : t -> int -> (Yojson.Safe.t, string) result
val check_invariants : t -> (unit, string) result
