partdown 2
assembly "16M Box case" {
  use base = part("base.part")
  use board = part("board.part")
  use lid = part("lid.part")
  use plug = part("plug.part")
  use insert_a = part("insert.part")
  use insert_b = part("insert.part")
  use screw_a = part("screw.part")
  use screw_b = part("screw.part")

  joint board_seat = fixed(base.base, board.base, same_way: true)
  joint lid_seat = fixed(base.base, lid.base, same_way: true)
  joint plug_seat = fixed(base.base, plug.base, same_way: true)
  joint insert_a_seat = fixed(base.insert_a, insert_a.top)
  joint insert_b_seat = fixed(base.insert_b, insert_b.top)
  joint screw_a_seat = fixed(lid.screw_a, screw_a.seat)
  joint screw_b_seat = fixed(lid.screw_b, screw_b.seat)

  fit insert_a_fit = pressed(insert_a, base, by: 0.35)
  fit insert_b_fit = pressed(insert_b, base, by: 0.35)
  fit screw_a_fit = threaded(screw_a, insert_a)
  fit screw_b_fit = threaded(screw_b, insert_b)
  fit plug_grip = pinched(plug, lid, by: 0.3)
}
